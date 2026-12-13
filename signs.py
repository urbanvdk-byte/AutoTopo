"""Conventions for mapped features and sheet key. All geometry uses model metres."""

from topo import INK, RED, GRID, GREEN, line, text, symbols, PALETTE
import shapely as S
import math

POINTS = {"GATES": "В", "BARRIERS": "Ш", "STREET_FURNITURE": "А"}
AREAS = {
    "PLAYGROUNDS": "дет. пл.",
    "SPORT_AREAS": "спорт. пл.",
    "BUILDINGS_MINOR": "гар.",
    "PARKING_AREAS": "Р",
}
DESCRIPTIONS = {
    "BUILDINGS": "Контур здания и номер дома",
    "RESIDENTIAL": "Этажность и жилое назначение",
    "BUILDINGS_MINOR": "Гараж или гаражный блок",
    "BUILDING_ENTRANCES": "Вход в здание",
    "ROAD_AXIS": "Ось дороги или проезда",
    "FOOTPATHS": "Пешеходная связь по оси",
    "STAIRS": "Лестница, условный знак",
    "CROWNS": "Возможная крона, проверить",
    "TREES": "Дерево, центр ствола",
    "TREE_ROWS": "Ряд деревьев без отдельных точек",
    "RELIEF_CONTOURS": "Горизонталь",
    "SLOPES": "Бровка, штрихи вниз по склону",
    "ESTIMATED_BANK": "Расчётный откос по горизонталям",
    "FENCES": "Ограждение, тип не установлен",
    "RETAINING_WALLS": "Подпорная стена",
    "GATES": "Ворота, положение по точке",
    "BARRIERS": "Шлагбаум, положение по точке",
    "STREET_FURNITURE": "Автобусная остановка",
    "PARKING_AREAS": "Парковочная площадка",
    "PLAYGROUNDS": "Детская площадка",
    "SPORT_AREAS": "Спортивная площадка",
    "GREEN_AREAS": "Зелёная зона, граница массива",
    "SHRUBS": "Кустарниковая растительность",
    "APPROX": "Приближённый контур",
    "GRID": "Пересечение линий сетки",
    "DIMENSIONS": "Габарит по контуру, м",
    "VERTICES": "Номер вершины в ведомости",
    "CADASTRE_PARCELS": "Граница земельного участка",
    "WATER": "Водный объект",
    "LAWNS": "Травяное покрытие",
    "CONFLICTS": "Конфликт источников",
}


def point_code(a):
    p = a["p"]
    l = a["layer"]
    if l == "STREET_FURNITURE" and p.get("highway") != "bus_stop":
        return None
    if l == "BARRIERS" and p.get("barrier") != "lift_gate":
        return None
    return POINTS.get(l)


def building_code(props):
    floors = str(props.get("building:levels", ""))
    if props.get("building") in ("apartments", "house", "residential", "detached"):
        return (floors if floors.isdigit() and int(floors) > 1 else "") + "Ж"
    return floors + " эт." if floors else ""


def point_sign(l, key, c, u, code):
    yield l, key, c.buffer(
        u * 1.35, quad_segs=10
    ), "000000", "ffffff", u * 0.15, "", None, 0
    yield text(l, key, c.coords[0], code, u * 1.78, "000000")


def sheet(span, scale):
    mm = span * 1000 / scale
    for name, w, h in [
        ("А4", 297, 210),
        ("А3", 420, 297),
        ("А2", 594, 420),
        ("А1", 841, 594),
        ("А0", 1189, 841),
        ("Спецформат", mm * 2.02, mm * 1.42),
    ]:
        if w >= 1.97 * mm and h >= 1.39 * mm:
            return (
                name,
                w,
                h,
                (w * scale / 1000 - span * 1.84) / 2 + span * 0.54,
                h * scale / 2000 - span * 0.07,
            )


def palette(l, stroke, fill, w):
    if l in ("BUILDINGS", "BUILDINGS_MINOR", "BUILDING_ROOFS", "BUILDING_ENTRANCES"):
        return "000000", "ffffff", w
    if l in ("PLAYGROUNDS", "SPORT_AREAS", "PARKING_AREAS", "PARKING_SPACES"):
        return "404946", "ffffff", 0.13
    return stroke, fill, w


def entries(p, scale, hidden):
    objs = [a for a in p["items"] if a["inside"] and a["layer"] not in hidden]
    keys = {a["layer"] for a in objs}
    if any(a["src"]=="terrain" for a in objs):
        keys.add("ESTIMATED_BANK")
        if not any(a["layer"]=="SLOPES" and a["src"]!="terrain" for a in objs):
            keys.discard("SLOPES")
    if "SERVICE_ROADS" in keys:
        keys.add("ROAD_AXIS")
    if (
        "BUILDINGS" in keys
        and "ADDRESS_TEXT" not in hidden
        and any("Ж" in building_code(a["p"]) for a in objs if a["layer"] == "BUILDINGS")
    ):
        keys.add("RESIDENTIAL")
    if "GRID" not in hidden:
        keys.add("GRID")
    if any(a.get("target") for a in objs):
        keys.add("DIMENSIONS")
        if scale <= 200:
            keys.add("VERTICES")
    if any(a["grade"] == "C" and a["src"] not in ("terrain","canopy","dem") for a in objs):
        keys.add("APPROX")
    for l in POINTS:
        if not any(a["layer"] == l and point_code(a) for a in objs):
            keys.discard(l)
    return [
        l
        for l in DESCRIPTIONS
        if l in keys
        and (l not in hidden or (l == "ROAD_AXIS" and "SERVICE_ROADS" in keys))
    ]


def legend(p, scale, hidden):
    r = p["report"]
    cx, cy = r["center"]
    s = r["span"] / 100

    def xy(x, y):
        return cx + x * s, cy + y * s

    def ln(x1, y1, x2, y2, w=0.07, col=INK):
        return line("LEGEND", "", [xy(x1, y1), xy(x2, y2)], col, w * s)

    def txt(x, y, t, h=1.38, col=INK):
        return text("LEGEND", "", xy(x, y), t, h * s, col)

    yield ln(54, 60, 130, 60, 0.2)
    yield ln(130, 60, 130, -74, 0.2)
    yield ln(130, -74, 54, -74, 0.2)
    yield txt(92, 56.7, "УСЛОВНЫЕ ОБОЗНАЧЕНИЯ", 1.93)
    yield ln(54, 53.5, 130, 53.5, 0.12)
    yield txt(92, 50.7, "Существующее положение по открытым картам", 1.34, GREEN)
    keys = entries(p, scale, hidden)
    gap = min(5.5, 88 / max(1, len(keys)))
    for i, l in enumerate(keys):
        y = 46.9 - (i + 0.5) * gap
        yield ln(57, y + gap / 2, 127, y + gap / 2, 0.045, "bac7c5")
        yield txt(102, y, DESCRIPTIONS[l], min(1.47, gap * 0.38))
        x = 67
        c = S.Point(xy(x, y))
        if l=="CROWNS":
            yield "LEGEND","",c.buffer(s),"678438","f2f7e8",.15*s,f"{.4*s} {.25*s}",None,0
        elif l in ("TREES","TREE_ROWS"):
            from topo import vegetation
            geom=c if l=="TREES" else S.LineString([xy(x-7,y),xy(x+7,y)])
            for mark in vegetation(l,"",geom,s):
                yield ("LEGEND",*mark[1:])
        elif l=="RELIEF_CONTOURS":
            yield ln(x-7,y,x+7,y,.13,"a5764c")
        elif l in ("SLOPES","ESTIMATED_BANK"):
            from topo import bank_ticks
            g=S.LineString([xy(x-7,y+.72),xy(x+7,y+.72)])
            col="98633a" if l=="ESTIMATED_BANK" else INK
            yield "LEGEND","",g,col,None,.14*s,"",None,0
            for tick in bank_ticks(g,s*.74):
                yield line("LEGEND","",tick,col,.1*s)
        elif l in POINTS:
            yield from point_sign("LEGEND", "", c, s, POINTS[l])
        elif l == "BUILDING_ENTRANCES":
            yield "LEGEND", "", c.buffer(
                s * 0.43
            ), "000000", "ffffff", 0.14 * s, "", None, 0
        elif l == "RESIDENTIAL":
            sample = next(
                building_code(a["p"])
                for a in sorted(p["items"], key=lambda a: not a.get("target"))
                if a["inside"]
                and a["layer"] == "BUILDINGS"
                and "Ж" in building_code(a["p"])
            )
            yield txt(x, y, sample, 1.68, "000000")
        elif l in ("ROAD_AXIS", "FOOTPATHS", "FENCES", "RETAINING_WALLS", "STAIRS"):
            g = S.LineString([xy(x - 7, y), xy(x + 7, y)])
            col, _, w = PALETTE[l]
            dash = {"ROAD_AXIS": "4 2.3", "FOOTPATHS": "1.4 1"}.get(l, "")
            yield "LEGEND", "", g, col, None, w * s, dash, None, 0
            for mark in symbols({"layer": l, "id": ""}, g, s):
                yield ("LEGEND", *mark[1:])
        elif l == "GRID":
            yield ln(x - 1.6, y, x + 1.6, y, 0.08, GRID)
            yield ln(x, y - 1.6, x, y + 1.6, 0.08, GRID)
        elif l == "DIMENSIONS":
            yield ln(x - 7, y - 0.75, x + 7, y - 0.75, 0.09, RED)
            for xx in (x - 6, x + 6):
                yield ln(xx - 0.55, y - 1.3, xx + 0.55, y - 0.2, 0.19, RED)
            yield txt(x, y + 0.51, "м", 1.45, RED)
        elif l == "VERTICES":
            yield "LEGEND", "", c.buffer(s * 0.36), RED, "ffffff", 0.14 * s, "", None, 0
            yield txt(x + 1.7, y, "1", 1.55, RED)
        else:
            col, fill, w = palette(l, *PALETTE.get(l, (INK, None, 0.18)))
            dash = ""
            if l in ("APPROX", "CONFLICTS"):
                col = "d58836" if l == "APPROX" else "d83c54"
                dash = "2 1"
            yield "LEGEND", "", S.box(
                *xy(x - 6, y - 1.31), *xy(x + 6, y + 1.31)
            ), col, fill, w * s, dash, None, 0
            if l in AREAS or l == "BUILDINGS":
                yield txt(x, y, AREAS.get(l, "№"), 1.37)
    yield ln(54, -42.5, 130, -42.5, 0.12)
    yield txt(92, -45.5, "ГРАНИЦЫ ПРИМЕНЕНИЯ", 1.59)
    for i, t in enumerate(
        [
            "Положение и размеры получены по картографическим данным.",
            "Применены упрощённые знаки. Ширина проездов, материал",
            "стен и ограждений требуют проверки на местности.",
            "План без полевой проверки. Для предпроектных работ.",
        ]
    ):
        yield txt(92, -49 - i * 2.56, t, 1.14, RED if i == 3 else INK)
    yield ln(54, -60.5, 130, -60.5, 0.12)
    yield ln(54, -68, 130, -68, 0.12)
    yield txt(92, -63.3, "КАРТОГРАФИЧЕСКАЯ ОСНОВА", 1.61)
    yield txt(92, -66.03, "Оформление для оценки существующей ситуации", 1.19)
    yield txt(68, -71, "GeoPlan AI", 1.54, GREEN)
    yield txt(94, -71, f"М 1 : {scale}", 1.54)
    yield txt(118, -71, "Формат " + sheet(r["span"], scale)[0], 1.3)
    for xx in (82, 106):
        yield ln(xx, -68, xx, -74)
