"""Mechanical requirement checks and fixed case parameters."""

import math
from .guide_bar_specs import ROWS

STOCK = {"round_bar": (36, 112), "hex_bar": (30, 94)}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    "body": ({"length": 4}, {"size": 2}),
    "groove": ({"width": 5}, {"depth": 3}, {"offset": 3}),
    "flats": ({"width": 18}, {"depth": 2}, {"offset": 3}, {"one": True}),
    "blind": ({"d": 9}, {"depth": 18}, {"offset": 2}),
    "drill": ({"d": 7}, {"depth": 16}, {"angle": 100}, {"offset": 2}),
    "bevel": ({"c": 1.2}, {"both": True}),
    "through": ({"d": 11}, {"offset": 2}, {"blind": True}),
    "parallel": (
        {"d": 6.5},
        {"offset": 3},
        {"angle": 25},
        {"blind": True},
        {"one": True},
    ),
    "orthogonal": (
        {"d": 7},
        {"offset": 3},
        {"angle": 0},
        {"blind": True},
        {"one": True},
    ),
}


def bind(case):
    _, roles = ROWS[case]
    total = {"G01": "body", **roles}
    FACTS[case] = tuple(total)
    CONTROLS[case] = tuple(
        ((f, {"override": (f, p)}) for f, r in total.items() for p in NEGATIVES[r])
    )


for _case in ROWS:
    bind(_case)


def add_case(case, stock, roles):
    if (
        case in ROWS
        or stock not in STOCK
        or (not roles)
        or any((r not in NEGATIVES or r == "body" for r in roles.values()))
    ):
        raise ValueError("Invalid isolated guide bar recipe")
    ROWS[case] = (stock, dict(sorted(roles.items())))
    bind(case)


def cross_spec(role):
    return ((5, 32, 0), (5, 60, 0)) if role == "parallel" else ((5, 30, 0), (6, 62, 90))


def checks(case, part):
    import numpy as np
    from .prototype_checker import (
        axis_span,
        cylindrical_faces,
        evaluator,
        stock as axis_selector,
    )

    e = evaluator()
    stock, roles = ROWS[case]
    size, length = STOCK[stock]
    is_hex = stock == "hex_bar"
    planes = [f for f in part.faces if f["type"] == "plane"]
    if is_hex:
        pair_rows = list(e._plane_pairs(part, size, "material"))
        if len(pair_rows) != 3:
            return [lambda: False for _ in FACTS[case]]
        normals = np.array([a["normal"] for a, b, *_ in pair_rows])
        axis_dir = np.cross(normals[0], normals[1])
        if np.linalg.norm(axis_dir) < 0.001:
            return [lambda: False for _ in FACTS[case]]
        axis_dir /= np.linalg.norm(axis_dir)
        offsets = [
            (a["point"] + b["point"]) @ a["normal"] / 2 for a, b, *_ in pair_rows
        ]
        axis = e.Axis(np.linalg.lstsq(normals, offsets, rcond=None)[0], axis_dir)
    else:
        axis = e.axis_of(part, axis_selector(size))
    limits = part.span(axis)
    extent = limits[1] - limits[0]

    def eq(a, b):
        return e.within(float(a), float(b))

    def match(values, expected):
        return all((eq(a, b) for a, b in zip(values, expected, strict=True)))

    def evaluate(sign):
        root = limits[0 if sign == 1 else 1]
        origin = axis.point(root)
        z = sign * axis.d
        at = lambda p: sign * (axis.t(p) - root)
        band = lambda f: tuple(sorted((sign * (s - root) for s in axis_span(axis, f))))

        def band_cylinder(d, kind, a, b):
            return any(
                (match(band(f), (a, b)) for f in cylindrical_faces(part, axis, kind, d))
            )

        def body():
            if not eq(extent, length):
                return False
            if not is_hex:
                return True
            angles = sorted(
                (
                    math.atan2(n @ axis.v, n @ axis.u) % math.tau
                    for n in [*normals, *-normals]
                )
            )
            return all(
                (
                    eq(math.degrees((b - a) % math.tau), 60)
                    for a, b in zip(angles, angles[1:] + angles[:1])
                )
            )

        def hex_chamfer():
            walls = [
                f
                for f in planes
                if abs(f["normal"] @ z) < 0.001
                and eq((f["point"] - origin) @ f["normal"], size / 2)
            ]
            if len(walls) != 6 or not all(
                (match(band(f), (0.8, extent)) for f in walls)
            ):
                return False
            faces = [
                f
                for f in planes
                if abs(f["normal"] @ z + 1 / math.sqrt(2)) < 0.003
                and match(band(f), (0, 0.8))
            ]
            return len(faces) == 6

        def chamfer():
            if is_hex:
                return hex_chamfer()
            fs = [
                f
                for f in e._coaxial_faces(part, axis, "cone")
                if f["kind"] == "ext" and eq(f["semi"], 45)
            ]
            return (
                len(fs) == 1
                and match(band(fs[0]), (0, 0.8))
                and eq(abs(at(fs[0]["apex"])), size / 2 - 0.8)
            )

        def blind():
            return band_cylinder(8, "int", 0, 16) and any(
                (
                    f["normal"] @ z < -0.999
                    and eq(at(f["point"]), 16)
                    and eq(f["face"].Area(), 16 * math.pi)
                    and axis.coaxial(f["face"].Center().toTuple(), f["normal"])
                    for f in planes
                )
            )

        def drilled():
            near = extent - 14
            tip = near - 3 / math.tan(math.radians(59))
            return band_cylinder(6, "int", near, extent) and any(
                (
                    f["kind"] == "int"
                    and eq(f["semi"], 59)
                    and match(band(f), (tip, near))
                    for f in e._coaxial_faces(part, axis, "cone")
                )
            )

        def flats():
            fs = [
                f["normal"]
                for f in planes
                if abs(f["normal"] @ z) < 0.001
                and eq((f["point"] - origin) @ f["normal"], size / 2 - 3)
                and match(band(f), (35, 55))
            ]
            return len(fs) == 2 and eq(fs[0] @ fs[1], -1)

        def centered_cross(d, h):
            found = []
            point = origin + h * z
            for g in e.cyl_groups(part, d, "int"):
                a = g["axis"]
                if (
                    abs(a.d @ z) > 0.001
                    or not eq(at(a.p), h)
                    or e.lines_dist(a.p, a.d, point, z) > e.LIN
                ):
                    continue
                if not part.runs_line(point, a.d, -size, size):
                    found.append(a.d)
            return found

        def crosses(role):
            orientations = [centered_cross(d, h) for d, h, _ in cross_spec(role)]
            if not all((len(known) == 1 for known in orientations)):
                return False
            a, b = (item[0] for item in orientations)
            if role == "orthogonal":
                return abs(a @ b) < 0.001
            return e.parallel(a, b) and (
                not is_hex or any((e.parallel(a, n) for n in normals))
            )

        tests = {
            "bevel": chamfer,
            "blind": blind,
            "drill": drilled,
            "flats": flats,
            "groove": lambda: band_cylinder(size - 4, "ext", extent - 12, extent - 8),
            "through": lambda: band_cylinder(10, "int", 0, extent)
            and (
                not part.runs_line(axis.p, axis.d, limits[0] - 0.05, limits[1] + 0.05)
            ),
            "parallel": lambda: crosses("parallel"),
            "orthogonal": lambda: crosses("orthogonal"),
        }
        return (bool(body()), *(bool(tests[r]()) for r in roles.values()))

    choices = [evaluate(1), evaluate(-1)]
    best = max(map(sum, choices))
    result = [
        all(items)
        for items in zip(*(row for row in choices if sum(row) == best), strict=True)
    ]
    return [lambda valid=valid: valid for valid in result]
