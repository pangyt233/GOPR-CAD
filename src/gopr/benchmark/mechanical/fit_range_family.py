"""Mechanical requirement checks and fixed case parameters."""

from .fit_range_specs import ROWS

STOCK = "fit_range"
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    "body": ({"id": 24.5}, {"height": 46}, {"od": 42}, {"od": 32.5}),
    "chamfer": ({"size": 0.9}, {"single": True}),
    "radial": ({"d": 4}, {"offset": 3}, {"pierce": True}, {"blind": True}),
    "flats": ({"depth": 2}, {"single": True}, {"offset": 3}, {"thin": True}),
    "groove": ({"width": 4}, {"depth": 0.6}, {"depth": 2}, {"offset": 3}),
}


def bind(case):
    roles = {"G01": "body", **ROWS[case]}
    FACTS[case] = tuple(roles)
    CONTROLS[case] = tuple(
        ((f, {"override": (f, p)}) for f, r in roles.items() for p in NEGATIVES[r])
    )
    ALTERNATIVES[case] = {"alternate": True}


for _case in ROWS:
    bind(_case)


def add_case(case, details):
    if (
        case in ROWS
        or not details
        or any((r not in NEGATIVES or r == "body" for r in details.values()))
    ):
        raise ValueError("Invalid isolated fit sleeve recipe")
    ROWS[case] = dict(sorted(details.items()))
    bind(case)


def checks(case, part):
    from .prototype_checker import axis_span, evaluator

    e = evaluator()
    ax = e.axis_of(part, {"cyl": [24.15, 24.3], "kind": "int"})
    lo, hi = part.span(ax)
    internal = e._coaxial_faces(part, ax, "cyl")
    body_bores = [
        2 * f["r"]
        for f in internal
        if f["kind"] == "int" and 24.15 - e.LIN <= 2 * f["r"] <= 24.3 + e.LIN
    ]
    outside = [2 * f["r"] for f in internal if f["kind"] == "ext"]
    bore = min(body_bores, default=0)
    outer = max(outside, default=0)
    middle = (lo + hi) / 2
    planes = [f for f in part.faces if f["type"] == "plane"]

    def eq(a, b):
        return e.within(float(a), float(b))

    def body():
        return (
            bool(bore and outer)
            and eq(hi - lo, 44)
            and (outer <= 40 + e.LIN)
            and (outer - bore >= 10 - e.LIN)
            and (not part.runs_line(ax.p, ax.d, lo - 0.05, hi + 0.05))
        )

    def chamfer():
        seen = set()
        for f in e._coaxial_faces(part, ax, "cone"):
            if f["kind"] != "int" or not eq(f["semi"], 45):
                continue
            a, b = axis_span(ax, f)
            apex = ax.t(f["apex"])
            radii = sorted((abs(a - apex), abs(b - apex)))
            if (
                eq(b - a, 0.6)
                and eq(radii[0], bore / 2)
                and eq(radii[1], bore / 2 + 0.6)
            ):
                if eq(a, lo):
                    seen.add(0)
                if eq(b, hi):
                    seen.add(1)
        return len(seen) == 2

    def flats():
        normals = []
        for f in planes:
            n = f["normal"]
            if abs(n @ ax.d) >= 0.001:
                continue
            a, b = axis_span(ax, f)
            offset = (f["point"] - ax.p) @ n
            if (
                eq((a + b) / 2, middle)
                and eq(b - a, 14)
                and eq(outer / 2 - offset, 1.5)
                and (offset - bore / 2 >= 4 - e.LIN)
            ):
                normals.append(n)
        return len(normals) == 2 and eq(normals[0] @ normals[1], -1)

    def radial():
        point = ax.point(middle)
        found = 0
        for g in e.cyl_groups(part, 3, "int"):
            port = g["axis"]
            if (
                abs(port.d @ ax.d) > 0.001
                or not eq(ax.t(port.p), middle)
                or e.lines_dist(point, ax.d, port.p, port.d) > e.LIN
            ):
                continue
            runs = part.runs_line(point, port.d, -outer, outer)
            if len(runs) == 1:
                a, b = runs[0]
                found += (
                    eq(a, bore / 2)
                    and b >= outer / 2 - 1.5 - e.LIN
                    or (eq(b, -bore / 2) and a <= -outer / 2 + 1.5 + e.LIN)
                )
        return found == 1

    def groove():
        for f in internal:
            diameter = 2 * f["r"]
            if (
                f["kind"] != "int"
                or not 1 - e.LIN <= (diameter - bore) / 2 <= 1.5 + e.LIN
                or (outer - diameter) / 2 < 3 - e.LIN
            ):
                continue
            a, b = axis_span(ax, f)
            center = (a + b) / 2
            if eq(b - a, 3) and eq(min(center - lo, hi - center), 7):
                return True
        return False

    funcs = {"chamfer": chamfer, "flats": flats, "radial": radial, "groove": groove}
    return [body, *(funcs[r] for r in ROWS[case].values())]
