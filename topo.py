"""Plan annotations in projected metres. Keep source geometry untouched."""

import math, io, csv
import numpy as np
import shapely as S
from shapely.geometry import shape
from pyproj import Geod, Transformer

INK = "273539"
RED = "aa402b"
GREEN = "39705c"
GRID = "628693"
PALETTE = {
    "BUILDINGS": ("303838", "f1eee4", 0.24),
    "BUILDINGS_MINOR": ("434749", "f7f5ee", 0.18),
    "BUILDING_ROOFS": ("52595a", "ffffff", 0.16),
    "ROAD_AXIS": ("606663", None, 0.19),
    "SERVICE_ROADS": ("606663", None, 0.17),
    "FOOTPATHS": ("68645b", None, 0.15),
    "PARKING_AREAS": ("62767c", "f5f8f8", 0.14),
    "GREEN_AREAS": ("679572", "eef6e6", 0.15),
    "SHRUBS": ("5d865d", "e1eed8", 0.16),
    "LAWNS": ("7b9b69", "f1f8e9", 0.13),
    "FENCES": ("414546", None, 0.14),
    "RETAINING_WALLS": ("353836", None, 0.28),
    "STAIRS": ("313737", None, 0.16),
    "PROJECT_BOUNDARY": ("5b8381", None, 0.16),
    "BUILDING_ENTRANCES": ("323737", "ffffff", 0.15),
}


class Label(str):
    def __new__(cls, value, angle=0):
        s = super().__new__(cls, value)
        s.angle = angle
        return s


def line(layer, key, points, col=INK, width=0.12):
    return layer, key, S.LineString(points), col, None, width, "", None, 0


def text(layer, key, xy, t, h, col=INK, angle=0):
    return layer, key, S.Point(xy), col, None, 0, "", Label(str(t), angle), h


def readable(v):
    return (math.degrees(math.atan2(v[1], v[0])) + 90) % 180 - 90


def rectangle(g):
    # Evaluate hull edge orientations in local coordinates to avoid UTM cancellation.
    hull = np.array(g.convex_hull.exterior.coords)
    xy = hull - hull[0]
    edges = np.diff(xy, axis=0)
    edges /= np.linalg.norm(edges, axis=1)[:, None]
    best = math.inf
    for u,v in edges:
        axes = np.array([[u,v],[-v,u]])
        rotated = xy @ axes.T
        lo, bottom = rotated.min(axis=0)
        hi, top = rotated.max(axis=0)
        area = (hi-lo)*(top-bottom)
        if area < best:
            best = area
            result = np.array([[lo,bottom],[hi,bottom],[hi,top],[lo,top],[lo,bottom]]) @ axes + hull[0]
    return result


def metrics(g):
    if g.geom_type not in ("Polygon", "MultiPolygon") or not g.area:
        return {}
    corners = np.array(rectangle(g))
    dims = np.linalg.norm(np.diff(corners[:3], axis=0), axis=1)
    return dict(
        length_m=round(max(dims), 2),
        width_m=round(min(dims), 2),
        area_m2=round(g.area, 2),
        perimeter_m=round(g.length, 2),
    )


def targets(p):
    area = shape(p["items"][-1]["geometry"])
    for a in p["items"]:
        if a.get("target") and a["inside"]:
            g = shape(a["geometry"])
            if g.area and area.covers(g):
                yield a, g


def report(p):
    return dict(
        method="Габариты минимального повёрнутого прямоугольника. Размеры в проекции UTM по картографическим контурам, без полевой проверки.",
        area_m2=round(shape(p["items"][-1]["geometry"]).area, 2),
        buildings=[
            dict(id=a["id"], number=a["p"].get("addr:housenumber"), **metrics(g))
            for a, g in targets(p)
        ],
    )


def schedule(p):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(
        [
            "Дом",
            "Источник",
            "EPSG",
            "Вершина",
            "Следующая",
            "E, м",
            "N, м",
            "Сторона в проекции, м",
            "На эллипсоиде WGS84, м",
        ]
    )
    epsg = p["report"]["epsg"]
    to_ll = Transformer.from_crs(epsg, 4326, always_xy=True).transform
    geod = Geod(ellps="WGS84")
    for a, g in targets(p):
        for j, part in enumerate(S.get_parts(g), 1):
            points = list(part.exterior.coords)
            for i, (u, v) in enumerate(zip(points, points[1:])):
                d = geod.inv(*to_ll(*u), *to_ll(*v))[2]
                w.writerow(
                    [
                        a["p"].get("addr:housenumber"),
                        a["id"],
                        epsg,
                        str(i + 1) if g.geom_type == "Polygon" else f"{j}-{i+1}",
                        (
                            str((i + 1) % (len(points) - 1) + 1)
                            if g.geom_type == "Polygon"
                            else f"{j}-{(i+1)%(len(points)-1)+1}"
                        ),
                        *[
                            f"{n:.2f}".replace(".", ",")
                            for n in (*u, math.dist(u, v), d)
                        ],
                    ]
                )
    return buf.getvalue().encode("utf-8-sig")


def dimensions(p, unit):
    area = shape(p["items"][-1]["geometry"])
    ts = list(targets(p))
    for a, g in ts:
        key = a["id"]
        corners = np.array(rectangle(g))[:4]
        verts = S.get_coordinates(g)
        center = corners.mean(axis=0)
        for axis in (0, 1):
            options = []
            for i in [axis, axis + 2]:
                u = corners[i]
                v = corners[(i + 1) % 4]
                mid = (u + v) / 2
                n = mid - center
                n = n / np.linalg.norm(n)
                length = np.linalg.norm(v - u)
                t = (v - u) / length
                offset = min(unit * 5, length * 0.24)
                left = u + n * offset
                right = v + n * offset
                c = (left + right) / 2 + n * unit * 1.65
                if not area.covers(S.LineString([left, right, c])):
                    continue
                cost = sum(
                    max(0, 6 * unit - h.distance(S.LineString([left, right])))
                    for b, h in ts
                    if b["id"] != key
                )
                # Choose the outward side on close or adjoining buildings.
                cost -= (
                    min(
                        [h.distance(S.Point(c)) for b, h in ts if b["id"] != key] or [0]
                    )
                    * 0.03
                )
                options.append((cost, u, v, left, right, n, t, c, length))
            if not options:
                continue
            _, u, v, left, right, n, t, c, length = min(options, key=lambda o: o[0])
            h = min(2.62 * unit, length / 5)
            yield line(
                "DIMENSIONS",
                key,
                [left - t * h * 0.48, right + t * h * 0.48],
                RED,
                h * 0.077,
            )
            for end, sign in [(left, 1), (right, -1)]:
                proj = (verts - end) @ t * sign
                vertex = max(verts[proj < 0.02], key=lambda pt: pt @ n)
                yield line(
                    "DIMENSIONS",
                    key,
                    [vertex + n * 0.25 * h, end + n * h * 0.48],
                    RED,
                    h * 0.052,
                )
                tick = (n + t) * h * 0.33
                yield line("DIMENSIONS", key, [end - tick, end + tick], RED, h * 0.15)
            # Knock out linework underneath the dimension caption on both media.
            halo = S.Polygon(
                [
                    c + h * (t * i + n * j)
                    for i, j in [(-2.1, -0.53), (2.1, -0.53), (2.1, 0.53), (-2.1, 0.53)]
                ]
            )
            yield "DIMENSIONS", key, halo, "ffffff", "ffffff", 0.01, "", None, 0
            yield text(
                "DIMENSIONS",
                key,
                c,
                f"{length:.1f}".replace(".", ",") + " м",
                h,
                RED,
                readable(t),
            )


def step_for(span):
    return next(
        x for x in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500) if span / x <= 7
    )


def grid(p, context):
    r = p["report"]
    cx, cy = r["center"]
    span = r["span"]
    s = span / 100
    step = step_for(span)
    key = p["items"][-1]["id"]
    area = shape(p["items"][-1]["geometry"])
    xs = range(math.ceil((cx - span / 2) / step) * step, math.ceil(cx + span / 2), step)
    ys = range(math.ceil((cy - span / 2) / step) * step, math.ceil(cy + span / 2), step)
    for x in xs:
        for y in ys:
            if not area.contains(S.Point(x, y)):
                continue
            for u, v in [(s, 0), (0, s)]:
                yield line(
                    "GRID", key, [(x - u, y - v), (x + u, y + v)], GRID, s * 0.047
                )
        if not context:
            yield text("GRID", key, (x, cy + span * 0.518), str(x), s * 0.9, GRID)
            yield text("GRID", key, (x, cy - span * 0.518), str(x), s * 0.9, GRID)
    if not context:
        for y in ys:
            for side in (-1, 1):
                yield text(
                    "GRID",
                    key,
                    (cx + side * span * 0.518, y),
                    str(y),
                    s * 0.9,
                    GRID,
                    90,
                )


def symbols(a, h, unit):
    l = a["layer"]
    k = a["id"]
    if h.geom_type != "LineString" or h.length < unit:
        return
    if l in ("FENCES", "RETAINING_WALLS"):
        gap = unit * (5 if l == "FENCES" else 2.2)
        for d in np.arange(gap / 2, h.length, gap):
            u = np.array(h.interpolate(d - 0.2 * unit).coords[0])
            v = np.array(h.interpolate(d + 0.2 * unit).coords[0])
            t = v - u
            t = t / max(np.linalg.norm(t), 1e-8)
            n = np.array([-t[1], t[0]])
            c = (u + v) / 2
            if l == "FENCES":
                for sign in (-1, 1):
                    tick = (n + sign * t) * 0.38 * unit
                    yield line(l, k, [c - tick, c + tick], INK, 0.12 * unit)
            else:
                yield line(
                    l, k, [c - n * 0.39 * unit, c + n * 0.39 * unit], INK, 0.14 * unit
                )
    if l == "STAIRS":
        # Fixed-size sign, independent of actual tread count and width.
        d = h.length / 2
        delta = min(d, 0.95 * unit)
        u = np.array(h.interpolate(d - delta).coords[0])
        v = np.array(h.interpolate(d + delta).coords[0])
        t = v - u
        t = t / max(np.linalg.norm(t), 1e-8)
        n = np.array([-t[1], t[0]]) * unit * 0.86
        for sign in (-1, 1):
            yield line(l, k, [u + sign * n, v + sign * n], INK, 0.12 * unit)
        for c in np.linspace(u, v, 4):
            yield line(l, k, [c - n, c + n], INK, 0.12 * unit)


def frame(p, scale, note, credit, hidden):
    import textwrap

    r = p["report"]
    cx, cy = r["center"]
    s = r["span"] / 100

    def xy(x, y):
        return cx + x * s, cy + y * s

    def ln(coords, w=0.07, col=INK):
        return line("FRAME", "", [xy(x, y) for x, y in coords], col, w * s)

    def txt(x, y, t, h=1.04, col=INK):
        return text("FRAME", "", xy(x, y), t, s * h, col)

    yield ln([(-54, 60), (54, 60), (54, -74), (-54, -74), (-54, 60)], 0.2)
    yield ln([(-50, 50), (50, 50), (50, -50), (-50, -50), (-50, 50)], 0.1)
    for y in (53.5, -53.5, -60.5, -68):
        yield ln([(-54, y), (54, y)], 0.12)
    yield ln([(28, 60), (28, 53.5)])
    yield ln([(42, 60), (42, 53.5)])
    title = p["cfg"]["q"] or p["cfg"].get("filename", "")
    if p["report"].get("address_checks"):
        title = "Владивосток  /  ул. Калинина, 82 и 84"
    yield txt(-13, 57.85, "ПЛАН СУЩЕСТВУЮЩЕГО ПОЛОЖЕНИЯ", 1.8)
    yield txt(-13, 55.25, title[:75], 1.28, GREEN)
    yield txt(35, 57.7, "МАСШТАБ", 0.94)
    yield txt(35, 55.45, f"1 : {scale}", 1.64)
    yield txt(48, 56.7, "С", 1.4)
    yield ln(
        [(45, 54.4), (45, 59.1), (44.25, 56.8), (45, 57.4), (45.75, 56.8), (45, 59.1)],
        0.15,
    )
    step = step_for(r["span"])
    yield txt(-35, -55.95, f'WGS 84   /   UTM   /   EPSG {r["epsg"]}', 1.18)
    yield txt(-35, -58.25, f"Север сетки   •   Шаг {step} м   •   E, N в метрах", 0.98)
    yield ln([(-16, -53.5), (-16, -60.5)])
    scale_step = next(
        v for v in (200, 100, 50, 25, 20, 10, 5, 2, 1, 0.5, 0.25, 0.1) if v / s <= 18
    )
    bar = scale_step / s
    for i in range(2):
        x = -12 + i * bar
        yield ln([(x, -56.5), (x + bar, -56.5)], 0.55 if i == 0 else 0.13)
    for i in range(3):
        x = -12 + i * bar
        yield ln([(x, -56), (x, -57)], 0.1)
        yield txt(x, -58.25, f"{scale_step*i:g}" + (" м" if i == 2 else ""))
    yield ln([(31, -53.5), (31, -60.5)])
    yield txt(42.5, -55.95, "ПЛОЩАДЬ ОБЛАСТИ", 0.9)
    yield txt(
        42.5,
        -58.2,
        f'{shape(p["items"][-1]["geometry"]).area:,.0f} м²'.replace(",", " "),
        1.45,
    )
    yield txt(
        0,
        -62.25,
        "Линии дорог и дорожек показывают положение осей. По ним нельзя определять ширину покрытия.",
        1.03,
    )
    yield txt(
        0,
        -64.35,
        "Картографические данные   •   Без полевой проверки   •   Высоты не определялись",
        1.1,
        RED,
    )
    yield txt(0, -66.55, credit, 0.92)
    sources=p["report"]["sources"]
    if "canopy" in sources or "dem" in sources:
        refs=[]
        if "canopy" in sources: refs.append("Кроны по Meta/WRI CHM 2024, © Maxar 2016, CC BY 4.0")
        if "dem" in sources: refs.append("Рельеф по Mapzen Terrain, оценочно")
        yield txt(0,-67.95," • ".join(refs),.86)
    for i, t in enumerate(textwrap.wrap(note, 148)):
        yield txt(0, -69.4 - i * 1.58, t, 0.91)


def corners(p, unit):
    for a, g in targets(p):
        for j, part in enumerate(S.get_parts(g), 1):
            points = np.array(part.exterior.coords[:-1])
            busy = []
            for i, v in enumerate(points):
                name = str(i + 1) if g.geom_type == "Polygon" else f"{j}-{i+1}"
                k = a["id"]
                yield "VERTICES", k, S.Point(v).buffer(
                    unit * 0.34, quad_segs=6
                ), RED, "ffffff", unit * 0.17, "", None, 0
                best = None
                for radius in (2.9, 4.2, 5.5):
                    for t in np.arange(0, math.tau, math.pi / 12):
                        c = v + unit * radius * np.array([math.cos(t), math.sin(t)])
                        pt = S.Point(c)
                        if not part.contains(pt) or any(
                            np.linalg.norm(c - b) < unit * 2.7 for b in busy
                        ):
                            continue
                        score = pt.distance(part.exterior) - radius * unit * 0.65
                        if best is None or score > best[0]:
                            best = score, c
                if best:
                    c = best[1]
                    busy.append(c)
                    if np.linalg.norm(c - v) > unit * 2.7:
                        yield line(
                            "VERTICES",
                            k,
                            [v, c - 0.8 * unit * (c - v) / np.linalg.norm(c - v)],
                            RED,
                            0.09 * unit,
                        )
                    yield text("VERTICES", k, c, name, 1.77 * unit, RED)


def vegetation(layer, key, h, unit):
    if layer == "TREE_ROWS":
        yield layer, key, h, GREEN, None, .18*unit, f"{unit} {unit}", None, 0
        return
    if h.geom_type == "Point":
        yield layer, key, h.buffer(.92*unit), GREEN, "ffffff", .16*unit, "", None, 0
        yield layer, key, h.buffer(.16*unit), GREEN, GREEN, .08*unit, "", None, 0


def bank_ticks(h, unit, left=False):
    # Right-hand downhill convention for directed OSM earth banks.
    for i, d in enumerate(np.arange(.43*unit, h.length, .86*unit)):
        a = h.interpolate(max(0,d-.25*unit))
        b = h.interpolate(d+.25*unit)
        dx,dy = b.x-a.x,b.y-a.y
        norm = math.hypot(dx,dy)
        if norm < 1e-8:
            continue
        p = h.interpolate(d)
        length = (.98 if i%2 else 1.94)*unit*(-1 if left else 1)/norm
        yield [(p.x,p.y),(p.x+dy*length,p.y-dx*length)]


def slope_candidates(items):
    # Detect only the upper edge of a steep band, not every contour in it.
    from shapely.ops import substring
    levels = []
    banks = []
    for a in items:
        if a["layer"] == "RELIEF_CONTOURS":
            for g in S.get_parts(shape(a["geometry"])):
                levels.append((g, float(a["p"]["ele"])))
        elif a["layer"] == "SLOPES":
            banks.append(shape(a["geometry"]))
    if len(levels)<2:
        return
    tree = S.STRtree([g for g,z in levels])
    known = S.union_all(banks)
    for g,z in levels:
        nearby = [(levels[j][0],levels[j][1]-z) for j in tree.query(g,predicate="dwithin",distance=10)
                  if 0 < abs(levels[j][1]-z) <= 5]
        for sign in (-1,1):
            # Candidate neighbourhood by slope >= 1:3. Remove portions with
            # equally steep terrain above, plus existing mapped crests.
            zones = [line.buffer(min(10,abs(dz)*3)) for line,dz in nearby if dz*sign>0]
            if sign<0:
                band = g.intersection(S.union_all(zones))
            elif zones:
                band = band.difference(S.union_all(zones))
        if banks:
            band = band.difference(known.buffer(3))
        for seg in S.get_parts(band):
            if seg.length < 4:
                continue
            start=0
            previous=None
            n=math.ceil(seg.length)
            for i in range(n+1):
                side=None
                if i<n:
                    d=(i+.5)*seg.length/n
                    p=seg.interpolate(d)
                    a,b=seg.interpolate(d-.3),seg.interpolate(d+.3)
                    sides=set()
                    for lower,dz in nearby:
                        if dz>=0 or p.distance(lower)>min(10,-3*dz):
                            continue
                        q=lower.interpolate(lower.project(p))
                        cross=(b.x-a.x)*(q.y-p.y)-(b.y-a.y)*(q.x-p.x)
                        if abs(cross)>.35*p.distance(q) and p.distance(q)>.05:
                            sides.add(cross>0)
                    if len(sides)==1:
                        side=sides.pop()
                if side!=previous:
                    end=i*seg.length/n
                    if previous is not None and end-start>=4:
                        yield substring(seg,start,end), previous
                    previous,start=side,end
