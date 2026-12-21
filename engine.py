from pathlib import Path
import re, gzip, json, math, datetime, time, threading, hashlib
import shapely as S, pyproj, numpy as np
from shapely.geometry import mapping, shape
from pyodide.http import pyfetch

CENTER = [131.893079, 43.101131]
from functools import lru_cache


@lru_cache(maxsize=64)
def transformer(a, b):
    return pyproj.Transformer.from_crs(a, b, always_xy=True)


def transform(g, a, b):
    return S.transform(g, lambda xy: np.column_stack(transformer(a,b).transform(*xy.T)))


def classify(p):
    if p.get("man_made")=="embankment" or p.get("natural")=="earth_bank":
        return "SLOPES"
    if p.get("contour")=="elevation":
        return "RELIEF_CONTOURS"
    if p.get("entrance"):
        return "BUILDING_ENTRANCES"
    if p.get("building") and p["building"] != "no":
        return (
            "BUILDING_ROOFS"
            if p["building"] == "roof"
            else (
                "BUILDINGS_MINOR"
                if p["building"] in ("garage", "garages", "shed", "kiosk", "hut")
                else "BUILDINGS"
            )
        )
    for k, d in [
        (
            "amenity",
            dict(
                parking="PARKING_AREAS",
                parking_space="PARKING_SPACES",
                waste_disposal="WASTE_AREAS",
                waste_basket="STREET_FURNITURE",
                bench="STREET_FURNITURE",
                shelter="STREET_FURNITURE",
            ),
        ),
        (
            "leisure",
            dict(
                playground="PLAYGROUNDS",
                pitch="SPORT_AREAS",
                sports_centre="SPORT_AREAS",
                fitness_station="SPORT_AREAS",
                park="GREEN_AREAS",
                garden="GREEN_AREAS",
            ),
        ),
        (
            "natural",
            dict(
                tree="TREES",
                tree_row="TREE_ROWS",
                scrub="SHRUBS",
                wood="GREEN_AREAS",
                water="WATER",
                grassland="LAWNS",
            ),
        ),
        ("landuse", dict(grass="LAWNS", forest="GREEN_AREAS", meadow="LAWNS")),
        (
            "barrier",
            dict(
                fence="FENCES",
                gate="GATES",
                lift_gate="BARRIERS",
                retaining_wall="RETAINING_WALLS",
                wall="FENCES",
                kerb="CURBS",
                hedge="SHRUBS",
                bollard="BARRIERS",
            ),
        ),
    ]:
        if p.get(k) in d:
            return d[p[k]]
    h = p.get("highway")
    if p.get("area:highway") or (h and p.get("area") == "yes"):
        return "ROAD_SURFACE"
    if h:
        if p.get("footway") == "sidewalk":
            return "SIDEWALKS"
        if p.get("ramp") == "yes" and h != "steps":
            return "RAMPS"
        if h in (
            "construction",
            "proposed",
            "speed_camera",
            "give_way",
            "stop",
            "traffic_signals",
        ):
            return
        return dict(
            steps="STAIRS",
            service="SERVICE_ROADS",
            path="FOOTPATHS",
            footway="FOOTPATHS",
            pedestrian="FOOTPATHS",
            crossing="FOOTPATHS",
            bus_stop="STREET_FURNITURE",
            street_lamp="LIGHTING",
        ).get(h, "ROAD_AXIS")


def osm(d):
    nodes = {
        e["id"]: (e["lon"], e["lat"]) for e in d["elements"] if e["type"] == "node"
    }
    ways = {
        e["id"]: e["nodes"]
        for e in d["elements"]
        if e["type"] == "way" and "nodes" in e
    }
    for e in d["elements"]:
        p = e.get("tags", {})
        l = classify(p)
        if l and p.get("type") == "multipolygon":
            rings = {"outer": [], "inner": []}
            for member in e.get("members", []):
                if member["type"] != "way" or member["role"] not in rings:
                    continue
                refs = ways.get(member["ref"], [])
                if refs and all(i in nodes for i in refs):
                    rings[member["role"]].append(S.LineString([nodes[i] for i in refs]))
            outer, inner = [
                (
                    S.union_all(list(S.get_parts(S.polygonize(lines))))
                    if lines
                    else S.Polygon()
                )
                for lines in rings.values()
            ]
            g = outer.difference(inner)
            if not g.is_empty:
                yield "r" + str(e["id"]), l, g, dict(p, updated=e.get("timestamp"))
        if not l or e["type"] == "relation":
            continue
        if e["type"] == "node":
            g = S.Point(nodes[e["id"]])
        else:
            coords = (
                [nodes[i] for i in e["nodes"]]
                if "geometry" not in e
                else [(i["lon"], i["lat"]) for i in e["geometry"]]
            )
            if len(coords) < 2:
                continue
            g = (
                S.Polygon(coords)
                if len(coords) > 3
                and coords[0] == coords[-1]
                and l
                not in (
                    "FENCES",
                    "ROAD_AXIS",
                    "SERVICE_ROADS",
                    "FOOTPATHS",
                    "RETAINING_WALLS","SLOPES","TREE_ROWS","RELIEF_CONTOURS",
                )
                else S.LineString(coords)
            )
        yield e["type"][0] + str(e["id"]), l, g, dict(p, updated=e.get("timestamp"))


def rows(src, data):
    if src == "osm":
        yield from osm(data)
        return
    for a in data:
        if src == "cad" or src == "file":
            p = a["properties"]
            yield a["id"], a["layer"], shape(a["geometry"]), p
            continue
        p = {
            "building" if src == "buildings" else "highway": a["class"] or "yes",
            "sources": a["sources"],
            "release": a["release"],
        }
        if src == "transportation" and a["subtype"] != "road":
            continue
        l = classify(p)
        if l:
            yield a["id"], l, shape(a["geometry"]), p


def locate(q):
    from urllib.parse import unquote

    q = unquote(q.strip())
    if re.fullmatch(r"\d{2}:\d{2}:\d+:\d+", q):
        return list(shape(cadastre(q)[0]["geometry"]).centroid.coords[0])
    if re.fullmatch(
        r"(владивосток,? *)?(ул\.? *)?калинина,? *(82 *(и|,|–|-) *84|82|84)", q.lower()
    ):
        return (
            CENTER
            if "82" in q and "84" in q
            else [131.8930326, 43.1012846] if "82" in q else [131.8931254, 43.100977]
        )
    m = re.search(r"(-?\d+\.\d+)[, /]+(-?\d+\.\d+)", q)
    if m:
        a, b = map(float, m.groups())
        return [a, b] if "ll=" in q or "2gis" in q else [b, a]
    return resolved[q]

def cadastre(num):
    raise ValueError("Загрузите участок в GeoJSON и выберите слой Участки.")

# OSM data providers with global coverage and policies permitting app usage.
# https://wiki.openstreetmap.org/wiki/Overpass_API#Instances_with_global_data_coverage
OVERPASS_ENDPOINTS = (
    "https://maps.vk.com/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)


async def fetch_osm(bounds):
    from urllib.parse import urlencode
    from js import AbortSignal

    w, south, e, n = bounds
    query = (
        f"[out:json][timeout:25];(nwr({south},{w},{n},{e})"
        "[~'^(building|highway|amenity|leisure|natural|landuse|barrier|waterway|parking|entrance|building:part|man_made|place)$'~'.'];);"
        "(._;>;);out body;"
    )
    params = urlencode({"data": query})
    failures = []
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            response = await pyfetch(endpoint + "?" + params, signal=AbortSignal.timeout(35000))
            if not response.ok:
                raise RuntimeError(f"HTTP {response.status}")
            data = await response.json()
            if not isinstance(data, dict) or not isinstance(data.get("elements"), list):
                raise ValueError("некорректный ответ")
            if data.get("remark"):
                raise ValueError(str(data["remark"])[:140])
            return data, endpoint, failures
        except Exception as exc:
            host = endpoint.split("/")[2]
            detail = str(exc).replace("\n", " ")[:150]
            failures.append(f"{host}: {detail or type(exc).__name__}")
    raise RuntimeError("Оба сервера OSM не ответили корректно. " + "; ".join(failures))


async def process(cfg, files, old=None):
    q = cfg["q"]
    num = cfg["cad"]
    r = cfg["radius"]
    pts = [locate(i) for i in q.split(";") if i.strip()] if q else []
    if not q and not files and old:
        raise ValueError("Укажите адрес или исходный файл")
    if not pts and files:
        extent = S.unary_union([shape(f["geometry"]).envelope for f in files]).envelope
        pts = [list(extent.centroid.coords[0])]
    if not pts:
        raise ValueError("Укажите объект")
    lon, lat = np.mean(pts, axis=0).tolist()
    if not (-180 < lon < 180 and -80 < lat < 84):
        raise ValueError("Координаты вне диапазона UTM")
    epsg = (32600 if lat >= 0 else 32700) + int((lon + 180) // 6) + 1
    tr = pyproj.Transformer.from_crs(4326, epsg, always_xy=True).transform
    project = lambda g: S.transform(g, lambda xy: np.column_stack(tr(*xy.T)))
    center = project(S.Point(lon, lat))
    if cfg.get("polygon"):
        area = project(S.Polygon(cfg["polygon"]))
    elif not q and files and cfg["mode"] != "parcel":
        area = project(extent).buffer(max(cfg["radius"] * 0.03, 2)).envelope
    elif cfg["mode"] == "parcel":
        parcels = [
            shape(f["geometry"]) for f in files if f["layer"] == "CADASTRE_PARCELS"
        ] or [shape(f["geometry"]) for f in cadastre(num)]
        area = project(S.union_all(parcels))
    else:
        area = project(S.MultiPoint(pts)).convex_hull.buffer(r, quad_segs=64)
        if cfg["mode"] == "box":
            area = area.envelope
    if not area.is_valid or area.is_empty or area.area == 0:
        raise ValueError("Некорректная область")
    area = area.buffer(cfg["buffer"]) if cfg["buffer"] else area
    center = area.envelope.centroid
    span = max(np.subtract(area.bounds[2:], area.bounds[:2]))
    if span > 1500 or span < 2:
        raise ValueError("Допустимый размер области от 2 до 1500 м")
    context = area.envelope.buffer(min(span * 0.7, 190)).envelope
    b = [round(i, 6) for i in transform(context, epsg, 4326).bounds]
    report = dict(
        epsg=epsg,
        bounds=b,
        center=list(center.coords[0]),
        span=span,
        addresses=pts,
        sources={},
        duplicates=0,
        conflicts=[],
        fixed=0,
        parcel={},
        added=0,
    )
    raw = {}
    local = S.box(131.886,43.096,131.900,43.106).covers(S.box(*b))
    for s in cfg["sources"]:
        info = dict(date="2026-12-12",license="ODbL 1.0",status="cache")
        if local and (s!="osm" or not cfg["refresh"]):
            url = "data/"+("osm.gz" if s=="osm" else s+".json")
            payload = await (await pyfetch(url)).bytes()
            raw[s]=json.loads(gzip.decompress(payload) if payload.startswith(b"\x1f\x8b") else payload)
        elif s=="osm":
            try:
                raw[s], endpoint, failures = await fetch_osm(b)
                info.update(status="online",date=datetime.date.today().isoformat(),endpoint=endpoint)
                if failures:
                    info["attempt_errors"] = failures
            except Exception as exc:
                info.update(status="error",error=str(exc))
                if local:
                    # An explicitly requested refresh must not destroy the usable local snapshot.
                    try:
                        response = await pyfetch("data/osm.gz")
                        if not response.ok:
                            raise RuntimeError(f"HTTP {response.status}")
                        payload = await response.bytes()
                        raw[s] = json.loads(gzip.decompress(payload) if payload.startswith(b"\x1f\x8b") else payload)
                        info.update(status="cache")
                    except Exception:
                        pass
        else:
            info.update(status="error",error="Overture доступен в демонстрационной области.")
        report["sources"][s]=info
    if files:
        raw["file"] = files
        report["sources"]["file"] = dict(
            status="import", count=len(files), license="Материалы пользователя"
        )
    items = []
    byid = {}
    buildings = []
    addresses = {}
    seen = {}

    def add(key, l, g, p, src, grade):
        fid = src + ":" + key
        if fid in byid:
            if not byid[fid]["g"].equals_exact(g, 0.03) and area.intersects(g):
                report["conflicts"].append(fid)
                l = "CONFLICTS"
                grade = "D"
                fid += ":new"
            else:
                return
        inside = g.intersects(area)
        tag = (l, g.normalize().wkb)
        if tag in seen:
            if inside:
                report["duplicates"] += 1
            return
        if l.startswith("BUILDING") and g.area > 0 and l != "BUILDING_ROOFS":
            for other in buildings:
                h = other["g"]
                if not g.intersects(h):
                    continue
                common = g.intersection(h).area
                if common < 0.15 * min(g.area, h.area):
                    continue
                if common / g.union(h).area > 0.88:
                    other["p"].setdefault("matches", {})[fid] = p
                    if inside:
                        report["duplicates"] += 1
                    return
                if src != other["src"] or (src == "file" and other["src"] == "file"):
                    if inside:
                        report["conflicts"].append(fid)
                    l = "CONFLICTS"
                    grade = "D"
                    break
        a = dict(id=fid, layer=l, g=g, p=p, src=src, grade=grade, inside=inside)
        byid[fid] = a
        seen[tag] = a
        items.append(a)
        if l == "BUILDINGS" and g.area:
            buildings.append(a)
            if p.get("addr:housenumber") or src=="file":
                if inside or g.distance(center) < 160:
                    addresses[p.get("addr:housenumber",key)] = g
                if src=="file" or any(g.covers(project(S.Point(pt))) for pt in pts) or (
                    pts == [CENTER] and key in ("w106862511", "w106862513")
                ):
                    a["target"] = True
        elif l == "BUILDINGS_MINOR" and g.area:
            buildings.append(a)

    if old:
        for a in old:
            if a["layer"] != "PROJECT_BOUNDARY":
                add(
                    a["id"].split(":", 1)[1],
                    a["layer"],
                    shape(a["geometry"]),
                    a["p"],
                    a["src"],
                    a["grade"],
                )
    for src, d in raw.items():
        if not d:
            continue
        try:
            entries = list(rows(src, d))
        except Exception as exc:
            report["sources"][src].update(error=str(exc)[:180], status="error")
            continue
        network = {}
        if src == "transportation":
            for obj in items:
                if obj["src"] == "osm" and obj["g"].geom_type == "LineString":
                    network.setdefault(obj["layer"], []).append(obj["g"])
            network = {k: S.STRtree(v) for k, v in network.items()}
        for key, l, w, p in entries:
            g = project(w)
            if g.is_empty or not g.intersects(context):
                continue
            if not g.is_valid:
                g = S.make_valid(g)
                report["fixed"] += 1
            if g.is_empty:
                continue
            link = (
                ((p.get("sources") or [{}])[0].get("record_id", "") or "")
                if src in ("buildings", "transportation")
                else ""
            )
            match = byid.get("osm:" + link.split("@")[0])
            if src == "transportation" and l in network:
                tree = network[l]
                idx = tree.query(g, predicate="dwithin", distance=0.6)
                if len(idx):
                    # Compare sampled road centre lines without buffering a noded network.
                    sampled=S.get_coordinates(S.segmentize(g,0.4))
                    near,_=tree.query(S.points(sampled),predicate="dwithin",distance=0.6)
                    if len(np.unique(near))==len(sampled):
                        if match and key not in match["p"].setdefault(
                            "overture_segments", []
                        ):
                            match["p"]["overture_segments"].append(key)
                        if g.intersects(area):
                            report["duplicates"] += 1
                        continue
            if match and match["g"].hausdorff_distance(g) < 1:
                match["p"]["overture"] = key
                if g.intersects(area):
                    report["duplicates"] += 1
                continue
            if match and match["g"].hausdorff_distance(g) >= 1:
                if g.intersects(area):
                    report["conflicts"].append(src + ":" + key)
                add(key, "CONFLICTS", g, p, src, "D")
                continue
            add(
                key,
                l,
                g,
                p,
                src,
                (
                    "C"
                    if p.get("approximate")
                    or p.get("grade") == "C"
                    or "Microsoft" in str(p.get("sources", ""))
                    else "B"
                ),
            )
            if (
                (l == "ROAD_AXIS" or l == "SERVICE_ROADS")
                and g.geom_type == "LineString"
                and re.fullmatch(r"\d+(\.\d+)?", str(p.get("width")))
                and 0 < float(p["width"]) < 60
            ):
                add(
                    key + "-width",
                    "APPROXIMATE",
                    g.buffer(float(p["width"]) / 2, cap_style="flat"),
                    {"parent": key, "width": p["width"]},
                    src,
                    "C",
                )
    if not any(a["inside"] and a["grade"] != "D" for a in items):
        failures = [i["error"] for i in report["sources"].values() if i.get("error")]
        if failures:
            raise ValueError("Не удалось загрузить данные. " + "; ".join(failures) + " Повторите позже или загрузите GeoJSON.")
        raise ValueError("В выбранных границах нет подходящих объектов. Проверьте адрес и увеличьте область.")
    if not any(a["src"] == "file" and a["inside"] for a in items) and files:
        raise ValueError(
            "Геометрия файла вне области. Проверьте адрес и систему координат или очистите адрес."
        )
    if pts == [CENTER]:
        
        report["address_checks"] = {}
        for n, key, pos in [
            ("82", "osm:w106862511", [131.8930326, 43.1012846]),
            ("84", "osm:w106862513", [131.8931254, 43.100977]),
        ]:
            a = byid.get(key)
            if a:
                props = a["p"]
                report["address_checks"][n] = dict(
                    wgs84=pos,
                    source="Nominatim / OpenStreetMap",
                    id=key,
                    verified=bool(
                        props.get("addr:city") == "Владивосток"
                        and props.get("addr:street") == "улица Калинина"
                        and props.get("addr:housenumber") == n
                        and a["g"].covers(project(S.Point(pos)))
                    ),
                )
    report["quality"] = {
        "invalid": sum(not a["g"].is_valid for a in items if a["inside"]),
        "approximate": [a["id"] for a in items if a["inside"] and a["grade"] == "C"],
        "accuracy": "Картографическая, точность не нормирована. Класс B — векторная карта, C — приближённая, D — конфликт.",
    }
    report["geometry_crs"] = "EPSG:4326 → EPSG:" + str(epsg)
    report["notes"] = [
        "Условные знаки осей проездов и лестниц не определяют ширину и число ступеней.",
        "При совпадении Overture и OSM источники могут быть зависимы.",
        "Эталон из ТЗ не включён в основную геометрию.",
    ]
    for a in items:
        if a["layer"] == "CADASTRE_PARCELS":
            report["parcel"][a["id"]] = {
                n: round(g.intersection(a["g"]).area / g.area, 4)
                for n, g in addresses.items()
            }
    report["targets"] = [a["id"] for a in items if a.get("target")]
    add("area", "PROJECT_BOUNDARY", area, {}, "project", "B")
    for a in items:
        a["geometry"] = mapping(a.pop("g"))
    return dict(cfg=cfg, items=items, report=report)

import signs
import topo, terrain
from html import escape
NOTE = "Схема существующего положения выполнена на основании доступных картографических и пространственных данных. Не является результатом инженерно-геодезических изысканий. Геометрия отдельных объектов и пространственные характеристики подлежат уточнению в соответствии с задачами проектирования."
CREDIT = "© OpenStreetMap contributors • openstreetmap.org/copyright • Overture Maps Foundation • ODbL 1.0"
styles = {
    "WATER": ("a1c9de", "d5efff", 0.34),
    "GREEN_AREAS": ("8db995", "cfe8cd", 0.28),
    "LAWNS": ("a4bf93", "dceccc", 0.24),
    "SHRUBS": ("91ac7c", "c3ddb2", 0.3),
    "ROAD_SURFACE": ("abb5bd", "ffffff", 0.32),
    "APPROXIMATE": ("df962d", "fff8ef", 0.32),
    "PARKING_AREAS": ("8faabe", "e2eaf3", 0.28),
    "PARKING_SPACES": ("879ca6", "e7eef8", 0.22),
    "PLAYGROUNDS": ("cfaa75", "f5e1bc", 0.32),
    "SPORT_AREAS": ("86b0a1", "c0dfd4", 0.36),
    "ROAD_AXIS": ("8e999c", None, 1.05),
    "SERVICE_ROADS": ("929ea4", None, 0.8),
    "FOOTPATHS": ("98a096", None, 0.45),
    "SIDEWALKS": ("969e92", None, 0.55),
    "RETAINING_WALLS": ("787975", None, 0.54),
    "RELIEF_CONTOURS": ("a5764c", None, .19),
    "SLOPES": ("313833", None, .31),
    "TREE_ROWS": ("39705c", None, .26),
    "CROWNS": ("688837", None, .18),
    "TREES": ("39705c", "ffffff", .28),
    "FENCES": ("777f79", None, 0.24),
    "STAIRS": ("58666b", None, 0.48),
    "BUILDINGS_MINOR": ("7f8a91", "dfe3e4", 0.35),
    "BUILDING_ROOFS": ("717c83", "eef0f1", 0.36),
    "BUILDINGS": ("596972", "d6dcdf", 0.44),
    "BUILDING_ENTRANCES": ("506068", "ffffff", 0.25),
    "CADASTRE_PARCELS": ("bb5470", None, 0.64),
    "CONFLICTS": ("dc4848", None, 0.65),
    "PROJECT_BOUNDARY": ("008e83", None, 0.76),
}


def parts(g):
    if hasattr(g, "geoms"):
        for h in g.geoms:
            yield from parts(h)
    elif not g.is_empty:
        yield g


def cut(p, hidden, context=False):
    area = shape(p["items"][-1]["geometry"])
    for a in sorted(
        p["items"],
        key=lambda x: list(styles).index(x["layer"]) if x["layer"] in styles else 16,
    ):
        if a["layer"] in hidden or (not context and not a["inside"]):
            continue
        g = shape(a["geometry"])
        if not context and a["layer"] != "PROJECT_BOUNDARY" and not area.covers(g):
            g = g.intersection(area)
        if not g.is_empty:
            yield a, g


def scene(p, hidden, mode, scale, context=False):
    technical = mode == "topo"
    unit = min(scale / 500, p["report"]["span"] / 110)
    if technical and "GRID" not in hidden:
        yield from topo.grid(p, context)
    objects = list(cut(p, hidden, context))
    labels = []
    busy = []
    street = set()
    area = shape(p["items"][-1]["geometry"])
    for a, g in objects:
        l = a["layer"]
        stroke, fill, w = styles.get(l, ("677a81", "edf1eb", 0.34))
        if a.get("target"):
            stroke, fill, w = "007d74", "1aa995", 0.75
        if mode == "cad" and not l.startswith(("CADASTRE", "PROJECT", "BUILDING")):
            continue
        if mode == "combined" and l.startswith("CADASTRE"):
            w = 1.1
        dash = (
            "4 2.3"
            if l == "PROJECT_BOUNDARY"
            else "1.4 1" if l in ("FENCES", "FOOTPATHS", "BUILDING_ROOFS") else ""
        )
        if technical:
            stroke, fill, w = topo.PALETTE.get(l, (stroke, fill, w * 0.52))
            if a.get("target"):
                stroke, fill, w = "222e30", "f4e3c9", 0.36
            stroke, fill, w = signs.palette(l, stroke, fill, w)
            w *= unit * 1.22
            if l in ("ROAD_AXIS", "SERVICE_ROADS"):
                dash = "4 2.3"
            if l == "FENCES":
                dash = ""
        if a["grade"] in ("C", "D"):
            stroke = "d58836" if a["grade"] == "C" else "d83c54"
            dash = "2 1"
        if mode == "mono":
            stroke = "263238"
            fill = "ececec" if fill else None
        for h in parts(g):
            if l=="CROWNS":
                yield l,a["id"],h.buffer(1.05*unit),"678438","f2f7e8",.15*unit,f"{.4*unit} {.25*unit}",None,0
                continue
            if l=="RELIEF_CONTOURS" and a["src"]=="dem":
                stroke,dash="a5764c",""
            if l in ("TREES","TREE_ROWS"):
                yield from topo.vegetation(l,a["id"],h,unit)
                continue
            if l=="SLOPES" and h.geom_type=="LineString":
                col="98633a" if a["src"]=="terrain" else stroke
                yield l,a["id"],h,col,None,.17*unit,"",None,0
                for tick in topo.bank_ticks(h,unit,a["p"].get("downhill")=="left"):
                    mark=S.LineString(tick)
                    if context or area.covers(mark):
                        yield topo.line(l,a["id"],tick,col,.11*unit)
                continue
            if technical and h.geom_type == "Point" and signs.point_code(a):
                yield from signs.point_sign(l, a["id"], h, unit, signs.point_code(a))
                continue
            if h.geom_type == "Point":
                h = h.buffer(
                    (0.42 * unit if technical else 0.68) if l != "TREES" else 1.6,
                    quad_segs=5,
                )
            yield (l, a["id"], h, stroke, fill, w, dash, None, 0)
            if technical:
                yield from topo.symbols(a, h, unit)
            elif l == "STAIRS" and h.length > 1 and h.geom_type == "LineString":
                mid = h.length / 2
                u = h.interpolate(mid - 0.4)
                v = h.interpolate(mid + 0.4)
                t = math.atan2(v.y - u.y, v.x - u.x)
                # conventional stair symbol, independent of flight length
                for d in (-0.6, 0, 0.6):
                    c = h.interpolate(mid + d)
                    line = S.LineString(
                        [
                            (c.x + i * math.sin(t), c.y - i * math.cos(t))
                            for i in (-1.1, 1.1)
                        ]
                    )
                    if context or area.covers(line):
                        yield (l, a["id"], line, stroke, None, 0.32, "", None, 0)
        props = a["p"]
        if l=="RELIEF_CONTOURS": continue
        target = a.get("target")
        name = props.get("addr:housenumber") or props.get("number")
        layer = "CADASTRE_TEXT" if l.startswith("CADASTRE") else "ADDRESS_TEXT"
        size = 6.9 if target else 4.2
        if technical and l in signs.AREAS and g.area > 20 * unit**2:
            if l != "BUILDINGS_MINOR" or props.get("building") in ("garages", "garage"):
                name = signs.AREAS[l]
                layer = "OTHER_TEXT"
        if l == "PARKING_AREAS" and g.area > 48:
            name = "Р" if technical else "P"
            layer = "OTHER_TEXT"
            size = 3.6
        if (
            l == "ROAD_AXIS"
            and props.get("name")
            and g.length > 45
            and props["name"] not in street
        ):
            name = props["name"].replace("улица ", "ул. ")
            layer = "STREET_TEXT"
            street.add(props["name"])
            size = 4.4
        code = signs.building_code(props) if technical and l == "BUILDINGS" else ""
        if code and not name and g.area > 28 * unit**2:
            name = code
            code = ""
        if (
            not name
            or layer in hidden
            or (not target and layer == "ADDRESS_TEXT" and "NEIGHBOURS" in hidden)
        ):
            continue
        c = g.centroid if g.covers(g.centroid) else g.representative_point()
        if layer == "STREET_TEXT":
            c = g.interpolate(0.5, normalized=True)
        size *= min(1.6, max(0.5, scale / 500))
        if technical:
            size = unit * (3.25 if target else 2.3 if layer == "STREET_TEXT" else 1.85)
            if layer == "STREET_TEXT":
                u = g.interpolate(0.45, normalized=True)
                v = g.interpolate(0.55, normalized=True)
                name = topo.Label(name, topo.readable([v.x - u.x, v.y - u.y]))
            if l == "BUILDINGS" and code and g.area > 125 * unit**2:
                floors = code
                yield topo.text(
                    layer, a["id"], (c.x, c.y - size * 0.75), floors, unit * 1.48
                )
                c = S.Point(c.x, c.y + size * 0.32)
        labels.append(
            (
                0 if target else 1,
                layer,
                a["id"],
                c,
                name if isinstance(name, topo.Label) else str(name),
                size,
                "ffffff" if target and mode not in ("topo", "mono") else "344754",
            )
        )
    for _, l, k, c, name, size, col in sorted(labels, key=lambda i: i[0]):
        w = len(name) * size * 0.33
        box = S.box(c.x - w, c.y - size * 0.55, c.x + w, c.y + size * 0.55)
        if (not context and not area.covers(box)) or any(
            b.intersects(box) for b in busy
        ):
            continue
        busy.append(box)
        yield (l, k, c, col, None, 0, "", name, size)

    if technical and not {"DIMENSIONS", "BUILDINGS"}.intersection(hidden):
        yield from topo.dimensions(p, unit)
    if (
        technical
        and scale <= 200
        and not {"VERTICES", "BUILDINGS"}.intersection(hidden)
    ):
        yield from topo.corners(p, unit)


def render(p, hidden, mode, scale, fmt):
    r = p["report"]
    cx, cy = r["center"]
    span = r["span"]
    border = span * 0.04
    entities=[]
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{(span+2*border)*1000/scale}mm" height="{(span+5*border)*1000/scale}mm" viewBox="{-span/2-border} {-span/2-border} {span+2*border} {span+5*border}"><rect x="-60%" y="-60%" width="150%" height="150%" fill="white"/>'
    ]

    if mode == "topo":
        _, mmw, mmh, x0, y0 = signs.sheet(span, scale)
        width, height = mmw * scale / 1000, mmh * scale / 1000
        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{mmw}mm" height="{mmh}mm" viewBox="{-x0} {-y0} {width} {height}"><rect x="{-x0}" y="{-y0}" width="{width}" height="{height}" fill="white"/>'
        ]

    if fmt == "legend":
        step = span / 100
        svg = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="760" height="920" viewBox="{step*54} {-step*48} {76*step} {step*92}">'
        ]

    def foot():
        if mode == "topo":
            yield from topo.frame(p, scale, NOTE, CREDIT, hidden)
            yield from signs.legend(p, scale, hidden)
            return
        import textwrap

        for i, t in enumerate(
            [f"EPSG:{r['epsg']}   •   1:{scale}   •   " + CREDIT]
            + textwrap.wrap(NOTE, 125)
        ):
            yield (
                "FRAME",
                "",
                S.Point(cx, cy - span / 2 - border * (0.65 + i * 0.62)),
                "334455",
                None,
                0,
                "",
                t,
                span * 0.008,
            )

    import itertools

    primitives = (
        signs.legend(p, scale, hidden)
        if fmt == "legend"
        else itertools.chain(scene(p, hidden, mode, scale), foot())
    )
    for l, k, g, col, fill, w, dash, name, size in primitives:
        angle = getattr(name, "angle", 0)
        if fmt=="dxf":
            entities.extend(dxf_entity(l,g,col,name,size,angle))
            continue
        if name:
            svg.append(
                f'<text transform="translate({g.x-cx} {cy-g.y}) rotate({-angle})" x="0" y="{size*.34}" text-anchor="middle" font-family="DejaVu Sans" font-size="{size}" fill="#{col}">{escape(name)}</text>'
            )
            continue
        polygon = g.geom_type == "Polygon"
        rings = [g.exterior, *g.interiors] if polygon else [g]
        d = " ".join(
            "M"
            + " ".join(f"{x-cx:.4f},{cy-y:.4f}" for x, y in ring.coords)
            + ("Z" if polygon else "")
            for ring in rings
        )
        svg.append(
            f'<path d="{d}" fill-rule="evenodd" stroke="#{col}" fill="{("#"+fill) if polygon and fill else "none"}" stroke-width="{w}" stroke-linejoin="round" stroke-dasharray="{dash or "none"}"/>'
        )
    if fmt=="dxf":
        return ("0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1009\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n"+"".join(entities)+"0\nENDSEC\n0\nEOF\n").encode("cp1251","replace")
    return ("".join(svg)+"</svg>").encode()

def gis(p, hidden, fmt):
    features = []
    for a, g in cut(p, hidden):
        props = dict(
            a["p"],
            layer_name=a["layer"],
            source=a["src"],
            grade=a["grade"],
            fid_geo=a["id"],
        )
        features.append(
            dict(
                type="Feature",
                geometry=mapping(transform(g, p["report"]["epsg"], 4326)),
                properties=props,
            )
        )
    if fmt == "geojson":
        return json.dumps(
            dict(type="FeatureCollection", features=features), ensure_ascii=False
        ).encode()

def finish(p,id,parent,before):
    p.update(id=id,parent=parent,date=datetime.datetime.now(datetime.timezone.utc).isoformat())
    r = p["report"]
    p["items"]=[a for a in p["items"] if a["src"]!="terrain"]
    if any(a["layer"]=="RELIEF_CONTOURS" and a["src"]!="dem" for a in p["items"]):
        p["items"]=[a for a in p["items"] if a["src"]!="dem"]
        r["sources"].pop("dem",None)
    area=shape(p["items"][-1]["geometry"])
    manual=[shape(a["geometry"]) for a in p["items"] if a["src"]=="manual" and a["layer"]=="TREES"]
    if manual:
        tree=S.STRtree(manual)
        p["items"]=[a for a in p["items"] if a["src"]!="canopy" or not len(tree.query(shape(a["geometry"]),predicate="dwithin",distance=3))]
    for i,(g,left) in enumerate(topo.slope_candidates(p["items"][:])):
        p["items"].insert(-1,dict(id=f"terrain:{i}",layer="SLOPES",geometry=mapping(g),
            p=dict(downhill="left" if left else "right",method="По горизонталям, уклон ≥ 1:3"),
            src="terrain",grade="C",inside=area.intersects(g)))
    r["quality"]["approximate"]=[a["id"] for a in p["items"] if a["grade"]=="C" and a["inside"]]
    r.update(note=NOTE, credit=CREDIT, version=id, parent=parent)
    r["layers"] = {}
    for a in p["items"]:
        if a["inside"]:
            r["layers"][a["layer"]] = r["layers"].get(a["layer"], 0) + 1
    r["missing"] = sorted(
        (set(styles)-{"CROWNS"})
        - set(r["layers"])
        - {"PROJECT_BOUNDARY", "CONFLICTS", "APPROXIMATE"}
        | (
            {
                "RELIEF_CONTOURS",
                "RELIEF_POINTS",
                "UTILITIES",
                "CADASTRE_BUILDINGS",
                "SIDEWALKS",
                "LIGHTING",
                "TREES",
            }
            - set(r["layers"])
        )
    )


    def keys(items):
        return {a["id"]: a["layer"] for a in items if a["inside"]}

    prev, now = keys(before), keys(p["items"])
    r["added"] = len(now.keys() - prev.keys())
    r["removed"] = len(prev.keys() - now.keys())
    r["changed_layers"] = sorted(
        {(now.get(i) or prev.get(i)) for i in prev.keys() ^ now.keys()}
    )
    return p

def view(p, mode, scale):
    r = p["report"]
    cx, cy = r["center"]
    index = {
        a["id"]: {k: v for k, v in a.items() if k != "geometry"} for a in p["items"]
    }
    r["measurements"] = topo.report(p)
    for a in p["items"]:
        if a["inside"] and a["layer"].startswith(("BUILDING", "PARKING", "CADASTRE")):
            index[a["id"]]["metrics"] = topo.metrics(shape(a["geometry"]))
    paths = []
    for l, k, g, col, fill, w, dash, name, size in scene(p, [], mode, scale, True):
        rings = [g.exterior, *g.interiors] if g.geom_type == "Polygon" else [g]
        xy = [
            [[round(x - cx, 2), round(cy - y, 2)] for x, y in ring.coords]
            for ring in rings
        ]
        paths.append(
            [
                l,
                k,
                xy,
                col,
                fill if g.geom_type == "Polygon" else None,
                w,
                dash,
                name,
                size,
                getattr(name, "angle", 0),
            ]
        )
    return dict(cfg=p["cfg"], report=r, parent=p["parent"], index=index, paths=paths)


def coordinates(p, points):
    r=p["report"]
    x, y = r["center"]
    fn = pyproj.Transformer.from_crs(r["epsg"], 4326, always_xy=True).transform
    return [fn(x + u, y - v) for u, v in points]


def dxf_entity(layer,g,col,name,size,angle):
    if name:
        v=" ".join(str(name).splitlines())[:250]
        yield f"0\nTEXT\n8\n{layer}\n10\n{g.x}\n20\n{g.y}\n40\n{size*.73}\n1\n{v}\n50\n{angle}\n72\n1\n11\n{g.x}\n21\n{g.y}\n73\n2\n"
    else:
        for ring in ([g.exterior,*g.interiors] if g.geom_type=="Polygon" else [g]):
            pts=list(ring.coords)
            if len(pts)==1:
                yield f"0\nPOINT\n8\n{layer}\n10\n{pts[0][0]}\n20\n{pts[0][1]}\n"
            else:
                yield f"0\nPOLYLINE\n8\n{layer}\n66\n1\n70\n0\n10\n0\n20\n0\n30\n0\n"
                for x,y in pts:
                    yield f"0\nVERTEX\n8\n{layer}\n10\n{x}\n20\n{y}\n"
                yield f"0\nSEQEND\n8\n{layer}\n"

import base64, uuid
resolved={}
async def run(request):
    req=json.loads(request)
    p=req.get("plan")
    op=req["op"]
    mode,scale=req["mode"],int(req["scale"])
    if op=="extent":
        result=list(transform(shape(p["items"][-1]["geometry"]).envelope,p["report"]["epsg"],4326).exterior.coords)
    elif op=="review":
        before=p["items"][:]
        a=next(a for a in before if a["src"]=="canopy" and a["id"]==req["keyId"])
        p["items"].remove(a)
        if req["action"]=="accept":
            p["items"].insert(-1,dict(a,layer="TREES",src="manual",id="manual:"+uuid.uuid4().hex,
                                      p={"Источник":"Крона Meta/WRI, принята пользователем"}))
        else:
            p.setdefault("rejectedCrowns",[]).append(a["geometry"]["coordinates"])
        result=finish(p,req["id"],p["id"],before)
    elif op=="analyse":
        before=p["items"][:]
        terrain.analyse(p,req["dem"],req["trees"])
        result=finish(p,req["id"],p["parent"] if req.get("building") else p["id"],before)
    elif op=="mark":
        before=p["items"][:]
        area=shape(before[-1]["geometry"])
        layer=req["layer"]
        points=[(p["report"]["center"][0]+u,p["report"]["center"][1]-v) for u,v in req["points"]]
        for g in ([S.Point(pt) for pt in points] if layer=="TREES" else [S.LineString(points)]):
            if not area.covers(g) or not g.is_simple or (layer=="SLOPES" and g.length<.5):
                raise ValueError("Размещайте объекты внутри границы, без самопересечений.")
            p["items"].insert(-1,dict(id="manual:"+uuid.uuid4().hex,layer=layer,geometry=mapping(g),
                p=dict(downhill=req["side"]) if layer=="SLOPES" else {},src="manual",grade="B",inside=True))
        result=finish(p,req["id"],p["id"],before)
    elif op=="map":
        result=view(p,mode,scale)
    elif op=="coordinates":
        result=coordinates(p,req["body"])
    elif op=="export":
        result={}
        for fmt in req["formats"]:
            if fmt=="csv": content=topo.schedule(p)
            elif fmt=="json": content=json.dumps(p["report"],ensure_ascii=False,indent=2).encode()
            elif fmt=="geojson": content=gis(p,req["hidden"],fmt)
            else: content=render(p,req["hidden"],mode,scale,fmt)
            result[fmt]=base64.b64encode(content).decode()
    elif op=="projects":
        cfg=req["body"]
        if not (1<=cfg["radius"]<=750 and 0<=cfg["buffer"]<=750):
            raise ValueError("Проверьте радиус и буфер в метрах.")
        files=[]
        if cfg.get("upload"):
            doc=json.loads(base64.b64decode(cfg.pop("upload")).decode("utf-8-sig"))
            for f in doc.get("features",[doc]):
                props=f.get("properties") or {}
                l=props.get("layer_name")
                if l not in req["layers"]: l=classify(props) or cfg["layer"]
                feature=shape(f["geometry"])
                if l=="RELIEF_CONTOURS":
                    try:
                        z=float(next(props[k] for k in ("ele","elevation","height","ELEV","z") if k in props))
                    except (TypeError,StopIteration,ValueError):
                        zs=S.get_coordinates(feature,include_z=True)[:,2]
                        z=zs[0] if len(zs) and np.allclose(zs,zs[0]) else math.nan
                    if not math.isfinite(z):
                        raise ValueError("Для каждой горизонтали укажите ele в метрах или постоянную Z.")
                    props["ele"]=z
                if l=="TREES" and feature.geom_type not in ("Point","MultiPoint"):
                    raise ValueError("Деревья задаются точками.")
                if l in ("SLOPES","RELIEF_CONTOURS","TREE_ROWS") and feature.geom_type not in ("LineString","MultiLineString"):
                    raise ValueError("Для выбранного слоя нужны линии.")
                geom=mapping(S.force_2d(feature))
                files.append(dict(id=uuid.uuid4().hex,layer=l,properties=props,geometry=geom))
        if not cfg["q"] and files: cfg["sources"]=[]
        from urllib.parse import urlencode,unquote
        for address in cfg["q"].split(";"):
            if not address.strip():continue
            try: locate(address)
            except KeyError:
                import asyncio
                await asyncio.sleep(1.05)
                try:
                    url="https://nominatim.openstreetmap.org/search?"+urlencode(dict(q=address,format="jsonv2",limit=1))
                    hit=(await (await pyfetch(url,signal=__import__("js").AbortSignal.timeout(15000))).json())[0]
                    resolved[unquote(address.strip())]=[float(hit["lon"]),float(hit["lat"])]
                except Exception:
                    raise ValueError("Адрес не найден или поиск недоступен. Введите широту, долготу.")
        before=p["items"][:] if p else []
        if p and files and cfg["merge"] and not cfg["refresh"] and all(
            cfg.get(k)==p["cfg"].get(k) for k in ("q","polygon","radius","mode","buffer","sources")
        ):
            # Add field data without fetching or re-projecting existing geometry.
            result=p
            result["cfg"]=cfg
            area=shape(before[-1]["geometry"])
            count=0
            for f in files:
                g=transform(shape(f["geometry"]),4326,p["report"]["epsg"])
                if g.is_empty or not g.is_valid or not g.intersects(area):
                    continue
                count+=1
                result["items"].insert(-1,dict(id="file:"+f["id"],layer=f["layer"],geometry=mapping(g),
                    p=f["properties"],src="file",grade="B",inside=True,target=f["layer"]=="BUILDINGS"))
            if not count:
                raise ValueError("Нет корректных объектов внутри области.")
            result["report"]["sources"]["file"]=dict(status="import",count=count,license="Материалы пользователя")
        else:
            keep=before if cfg["merge"] else [a for a in before if a["src"] in ("manual","file") and a["layer"] in ("SLOPES","TREES","TREE_ROWS","RELIEF_CONTOURS")]
            result=await process(cfg,files,keep)
        if p:
            result["rejectedCrowns"]=p.get("rejectedCrowns",[])
        finish(result,req["id"],cfg["parent"],before)
    return json.dumps(result,ensure_ascii=False,default=str)
