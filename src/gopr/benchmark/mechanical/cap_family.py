"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
import math
from .cap_family_specs import ROWS


@dataclass(frozen=True)
class Blank:
    size: float
    height: float
    radius: float
    rise: float
    kind: str = "cylinder"
    top_size: float = 0


STOCK = {
    "cap_range": Blank(50, 10, 20, 7),
    "hex_contact": Blank(50, 12, 19, 8, "prism"),
    "round_contact": Blank(46, 10, 18, 7),
    "taper_contact": Blank(44, 14, 16, 6, "cone", 34),
}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    "body": ({"size": 2}, {"height": 2}, {"radius": 2.5}, {"rise": 2}, {"offset": 2}),
    "gland": ({"mean": 2}, {"width": 1}, {"depth": 3}, {"off": 2}),
    "flat": ({"width": 6}, {"depth": 3}, {"off": 2}),
    "square": ({"width": 14}, {"depth": 3}, {"off": 2}),
    "bevel": ({"size": 1.8}, {"upper": True}, {"both": True}),
    "round": ({"size": 2}, {"upper": True}),
    "blind": ({"d": 11}, {"depth": 6}, {"off": 2}),
    "counter": ({"d": 7}, {"depth": 7}, {"seat": 3}, {"head": 13}, {"off": 2}),
    "side_blind": ({"d": 5}, {"depth": 7}, {"off": 2}, {"depth": 52}),
}


def bind(case):
    stock, roles = ROWS[case]
    total = {"G01": "body", **roles}
    FACTS[case] = tuple(total)
    CONTROLS[case] = tuple(
        (
            (fact, {"override": (fact, p)})
            for fact, role in total.items()
            for p in NEGATIVES[role]
        )
    )
    if stock == "cap_range":
        ALTERNATIVES[case] = {"alternate": True}


for _case in ROWS:
    bind(_case)


def add_case(case, stock, roles):
    if (
        case in ROWS
        or stock not in STOCK
        or (not roles)
        or any((r not in NEGATIVES or r == "body" for r in roles.values()))
    ):
        raise ValueError("Invalid isolated capped-seat recipe")
    ROWS[case] = (stock, dict(sorted(roles.items())))
    bind(case)


def gland_sizes(stock):
    return (34, 4) if stock == "cap_range" else (28, 3)


def pocket_sizes(stock):
    return (12, 5) if stock == "cap_range" else (10, 4)


def checks(case, part):
    import numpy as np
    from .plate_checks import measured_pocket
    from .prototype_checker import axis_span, cylindrical_faces, evaluator

    e = evaluator()
    stock, roles = ROWS[case]
    b = STOCK[stock]
    planes = [f for f in part.faces if f["type"] == "plane"]
    caps = [f for f in part.faces if f["type"] == "sphere" and f["kind"] == "ext"]
    if not planes or len(caps) != 1:
        return [lambda: False for _ in FACTS[case]]
    guide = max(planes, key=lambda f: f["face"].Area())
    cap = caps[0]
    z = np.asarray(guide["normal"])
    cap_direction = np.asarray(cap["face"].Center().toTuple()) - cap["centre"]
    if cap_direction @ z < 0:
        z = -z
    line = e.Axis(cap["centre"], z)
    lo, hi = part.span(line)
    origin = line.point(lo)

    def eq(a, v):
        return e.within(float(a), float(v))

    def match(actual, expected):
        return all((eq(a, v) for a, v in zip(actual, expected, strict=True)))

    def at(point):
        return line.t(point) - lo

    def band(f):
        return tuple((t - lo for t in axis_span(line, f)))

    def seen(d, kind, start, end):
        return any(
            (
                match(band(f), (start, end))
                for f in cylindrical_faces(part, line, kind, d)
            )
        )

    def end_face(level, direction):
        return [
            f
            for f in planes
            if f["normal"] @ z * direction > 0.999 and eq(at(f["point"]), level)
        ]

    def exterior():
        if b.kind == "prism":
            angles = []
            for f in planes:
                n = f["normal"]
                if (
                    abs(n @ z) < 0.001
                    and eq((f["point"] - origin) @ n, b.size / 2)
                    and match(band(f), (0, b.height))
                ):
                    angles.append(math.atan2(n @ line.v, n @ line.u) % math.tau)
            angles.sort()
            return len(angles) == 6 and all(
                (
                    eq(math.degrees((t - s) % math.tau), 60)
                    for s, t in zip(angles, angles[1:] + angles[:1])
                )
            )
        if b.kind == "cone":
            for f in e._coaxial_faces(part, line, "cone"):
                apex = at(f["apex"])
                tangent = math.tan(math.radians(f["semi"]))
                if (
                    f["kind"] == "ext"
                    and match(band(f), (0, b.height))
                    and match(
                        (2 * abs(apex) * tangent, 2 * abs(b.height - apex) * tangent),
                        (b.size, b.top_size),
                    )
                ):
                    return True
            return False
        spans = [band(f) for f in cylindrical_faces(part, line, "ext", b.size)]
        return (
            bool(spans)
            and min((a for a, _ in spans)) <= 1.5 + e.LIN
            and (max((t for _, t in spans)) >= b.height - 1.5 - e.LIN)
        )

    def body():
        r = cap["r"]
        rise = hi - lo - b.height
        plausible = (
            18 - e.LIN <= r <= 22 + e.LIN and 6 - e.LIN <= rise <= 8 + e.LIN
            if stock == "cap_range"
            else match((r, rise), (b.radius, b.rise))
        )
        if not plausible or not (
            eq(at(cap["centre"]) + r, hi - lo)
            and eq(band(cap)[0], b.height)
            and exterior()
        ):
            return False
        return any((eq(f["face"].Area(), 2 * math.pi * r * rise) for f in caps))

    def gland():
        mean, w = gland_sizes(stock)
        return (
            seen(mean - w, "ext", 0, 2)
            and seen(mean + w, "int", 0, 2)
            and any((eq(f["face"].Area(), math.pi * mean * w) for f in end_face(2, -1)))
        )

    def flat():
        return any(
            (
                abs(f["normal"] @ z) < 0.001
                and eq((f["point"] - origin) @ f["normal"], b.size / 2 - 2)
                and match(band(f), (b.height / 2 - 2.5, b.height / 2 + 2.5))
                for f in planes
            )
        )

    def square():
        side, depth = pocket_sizes(stock)
        for f in end_face(depth, -1):
            edges = f["face"].Edges()
            if (
                not eq(f["face"].Area(), side * side)
                or len(edges) != 4
                or any(
                    (
                        edge.geomType() != "LINE" or not eq(edge.Length(), side)
                        for edge in edges
                    )
                )
            ):
                continue
            u = np.asarray(edges[0].tangentAt(0.5).toTuple())
            view = np.array([u, np.cross(-z, u), -z])
            measured = measured_pocket(
                part, origin + b.height * z, view, b.height, f, 0
            )
            if measured and match(measured, (0, 0, side, side, depth)):
                return True
        return False

    def bore(role):
        d, depth, entry = (10, 5, 0) if role == "blind" else (6, 6, 2)
        return (
            seen(d, "int", entry, depth)
            and (role == "blind" or seen(12, "int", 0, 2))
            and any(
                (
                    line.coaxial(f["face"].Center().toTuple(), f["normal"])
                    and eq(f["face"].Area(), math.pi * d * d / 4)
                    for f in end_face(depth, -1)
                )
            )
        )

    def edge(role):
        if role == "round":
            found = e._coaxial_faces(part, line, "torus")
            return len(found) == 1 and any(
                (
                    match((f["major"], f["minor"]), (b.size / 2 - 1.5, 1.5))
                    and match(band(f), (0, 1.5))
                    for f in found
                )
            )
        found = [
            f
            for f in e._coaxial_faces(part, line, "cone")
            if f["kind"] == "ext" and eq(f["semi"], 45)
        ]
        return (
            len(found) == 1
            and match(band(found[0]), (0, 1))
            and eq(abs(at(found[0]["apex"])), b.size / 2 - 1)
        )

    def side_blind():
        for g in e.cyl_groups(part, 4, "int"):
            ax = g["axis"]
            if abs(ax.d @ z) > 0.001 or not eq(at(ax.p), b.height / 2):
                continue
            center = origin + b.height / 2 * z
            if e.lines_dist(center, z, ax.p, ax.d) > e.LIN:
                continue
            for n in (ax.d, -ax.d):
                if not any(
                    (
                        f["normal"] @ n > 0.999
                        and eq((f["point"] - center) @ n, b.size / 2)
                        for f in planes
                    )
                ):
                    continue
                floor = center + n * (b.size / 2 - 5)
                if any(
                    (
                        f["normal"] @ n > 0.999
                        and np.linalg.norm(
                            np.asarray(f["face"].Center().toTuple()) - floor
                        )
                        <= e.LIN
                        and eq(f["face"].Area(), 4 * math.pi)
                        for f in planes
                    )
                ):
                    return True
        return False

    verifiers = {
        "gland": gland,
        "flat": flat,
        "square": square,
        "side_blind": side_blind,
    }
    for r in ("blind", "counter"):
        verifiers[r] = lambda r=r: bore(r)
    for r in ("round", "bevel"):
        verifiers[r] = lambda r=r: edge(r)
    return [body, *(verifiers[r] for r in roles.values())]
