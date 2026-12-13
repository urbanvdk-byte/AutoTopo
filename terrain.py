"""Contours from Terrarium pixel centres and approximate canopy points."""
import math
from collections import defaultdict
import numpy as np
import shapely as S
from shapely.geometry import shape, mapping
from pyproj import Transformer


def project_world(epsg, x, y):
    side=40075016.68557849
    project=Transformer.from_crs(3857,epsg,always_xy=True).transform
    return project((x-.5)*side,(.5-y)*side)


def contours(dem, epsg, area):
    heights=np.asarray(dem["grid"],dtype=float)
    y,x=np.indices(heights.shape)
    east,north=project_world(epsg,(x+dem["x0"]+.5)/2**20,(y+dem["y0"]+.5)/2**20)
    lines=defaultdict(list)
    # A consistent diagonal and interpolation order keep shared endpoints identical.
    step=2 if area.area<=250000 else 5
    for j in range(len(heights)-1):
        for i in range(len(heights[0])-1):
            a,b,c,d=(j,i),(j,i+1),(j+1,i+1),(j+1,i)
            for tri in [(a,b,c),(a,d,c)]:
                if not all(math.isfinite(heights[t]) for t in tri):
                    continue
                low,mid,high=sorted(tri,key=lambda t:heights[t])
                for z in range(step*(math.floor(heights[low]/step)+1),math.floor(heights[high])+1,step):
                    def cross(u,v):
                        t=(z-heights[u])/(heights[v]-heights[u])
                        return (round(east[u]+t*(east[v]-east[u]),3),round(north[u]+t*(north[v]-north[u]),3))
                    p=cross(low,high)
                    q=cross(low,mid) if z<=heights[mid] else cross(mid,high)
                    if p!=q:
                        lines[z].append((p,q))
    for z,segments in lines.items():
        merged=S.line_merge(S.MultiLineString(segments))
        for g in S.get_parts(merged.intersection(area)):
            if g.geom_type=="LineString" and g.length>1:
                yield z,g


def analyse(p,dem,trees):
    items=p["items"]
    r=p["report"]
    area=shape(items[-1]["geometry"])
    epsg=r["epsg"]
    def record(src,layer,i,g,props):
        items.insert(-1,dict(src=src,layer=layer,id=f"{src}:{i}",grade="C",inside=True,
                             geometry=mapping(g),p=props))
    if dem:
        items[:]=[a for a in items if a["src"]!="dem"]
        r["sources"].pop("dem",None)
        if not any(a["layer"]=="RELIEF_CONTOURS" for a in items):
            for i,(z,g) in enumerate(contours(dem,epsg,area)):
                record("dem","RELIEF_CONTOURS",i,g,dict(ele=z,model="Mapzen Terrarium z12"))
            r["sources"]["dem"]=dict(status="online",date="2026-12-13",
                license="Mapzen Terrain Tiles · AWS · шаг сетки около 28 м во Владивостоке. Модель для обзорной оценки.")
    if trees is not None:
        items[:]=[a for a in items if a["src"]!="canopy"]
        r["sources"]["canopy"]=dict(status="cache",date="2026-12-13",
            license="Meta & WRI (2024), High Resolution Canopy Height Maps · Maxar © 2016 · CC BY 4.0. Расчёт вершин крон.")
        if not trees:
            return
        excluded={"BUILDINGS":1,"BUILDINGS_MINOR":1,"WATER":0,"ROAD_AXIS":2,
                  "ROAD_SURFACE":0,"TREES":3,"SERVICE_ROADS":1.5}
        blockers=defaultdict(list)
        for a in items:
            if a["layer"] in excluded:
                blockers[excluded[a["layer"]]].append(shape(a["geometry"]))
        blockers[.5].extend(S.Point(pt) for pt in p.get("rejectedCrowns",[]))
        xx,yy,h=np.array(trees).T
        pts=S.points(*project_world(epsg,xx,yy))
        valid=S.contains(area,pts)
        for dist,geoms in blockers.items():
            if not geoms: continue
            idx,_=S.STRtree(geoms).query(pts,predicate="dwithin",distance=dist)
            valid[idx]=False
        for i in np.flatnonzero(valid):
            record("canopy","CROWNS",int(i),pts[i],{"Высота кроны по модели, м":int(h[i]),"Статус":"Проверить положение ствола"})
