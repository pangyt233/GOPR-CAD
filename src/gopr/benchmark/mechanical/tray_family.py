"""Mechanical requirement checks and fixed case parameters."""

import math

ROWS = {
    "R070": ("gland",),
    "R074": ("side",),
    "R080": ("fillet",),
    "S211": ("fillet", "gland"),
    "S212": ("pair", "side"),
    "S213": ("floor_hole",),
    "S219": ("floor_hole", "fillet"),
    "S222": ("side", "gland"),
    "S228": ("pair", "fillet"),
    "S234": ("floor_hole", "gland"),
    "S239": ("side", "fillet"),
    "S250": ("pair",),
    "S254": ("side", "fillet", "gland"),
    "S256": ("floor_hole", "fillet", "gland"),
    "S258": ("pair", "side", "fillet"),
}
FACTS = {k: tuple((f"G{i:02d}" for i in range(1, len(v) + 2))) for k, v in ROWS.items()}
NEGATIVE = {
    "gland": ({"gland_width": 4}, {"gland_depth": 1.6}, {"gland_diameter": 35}),
    "side": (
        {"side_variant": "blind"},
        {"side_variant": "through"},
        {"side_offset": 3},
        {"side_height": 10},
    ),
    "fillet": ({"radius": 3}, {"fillet_count": 3}),
    "pair": ({"spacing": 34}, {"drill": 6}, {"floor_variant": "blind"}),
    "floor_hole": ({"drill": 9}, {"floor_variant": "blind"}, {"floor_offset": 3}),
}
CONTROLS = {
    k: (
        ("G01", {"wall": 8}),
        ("G01", {"floor": 4}),
        ("G01", {"short_wall": 11.5}),
        ("G01", {"length": 94}),
        ("G01", {"inner_radius": 2}),
    )
    + tuple(
        (
            (f"G{i:02d}", novel)
            for i, feature in enumerate(features, 2)
            for novel in NEGATIVE[feature]
        )
    )
    for k, features in ROWS.items()
}
ALTERNATIVES = {k: {"wall": 11.75, "floor": 6.75} for k in ROWS}


def add_case(case, details):
    if case in ROWS or not details:
        raise ValueError("Duplicate tray or incomplete held-out feature recipe")
    details = dict(sorted(details.items()))
    if list(details) != [f"G{i:02d}" for i in range(2, len(details) + 2)] or any(
        (name not in NEGATIVE for name in details.values())
    ):
        raise ValueError(
            "Held-out tray fact groups differ from the reviewed construction"
        )
    ROWS[case] = tuple(details.values())
    FACTS[case] = ("G01", *details)
    template = next(iter(CONTROLS.values()))[:5]
    CONTROLS[case] = template + tuple(
        ((fact, option) for fact, name in details.items() for option in NEGATIVE[name])
    )
    ALTERNATIVES[case] = {"wall": 11.75, "floor": 6.75}


def checks(case, part):
    import numpy as np
    from .plate_checks import frame, measured_pocket
    from .prototype_checker import evaluator, face_bounds

    e = evaluator()
    origin, axes, dims = frame(part)
    l, w, h = dims

    def eq(a, b):
        return e.within(float(a), float(b))

    def limits(face):
        return face_bounds(face, origin, axes)

    def evaluate(origin, axes):
        z = axes[2]
        planes = [f for f in part.faces if f["type"] == "plane"]
        axis = e.Axis(origin, z)
        options = []
        for face in planes:
            level = (face["point"] - origin) @ z
            if face["normal"] @ z > 0.999 and 4 - e.LIN <= level <= 8 + e.LIN:
                pocket = measured_pocket(part, origin, axes, h, face, 0)
                if pocket:
                    options.append((pocket, level))
        if not options:
            return [False] * len(FACTS[case])
        cavity, floor = max(options, key=lambda item: item[0][2] * item[0][3])
        x, y, inside_l, inside_w, _ = cavity
        width_wall, length_wall = ((w - inside_w) / 2, (l - inside_l) / 2)
        body = all(
            (
                eq(l, 90),
                eq(w, 60),
                eq(h, 16),
                eq(x, 0),
                eq(y, 0),
                eq(width_wall, length_wall),
                9 - e.LIN <= width_wall <= 12 + e.LIN,
                5 - e.LIN <= floor <= 7 + e.LIN,
            )
        )

        def floor_holes(d, targets):
            found = []
            for group in e.cyl_groups(part, d, "int"):
                a = group["axis"]
                if not e.parallel(a.d, z):
                    continue
                p = (a.p - origin) @ axes.T
                bounds = [face_bounds(f, origin, axes) for f in group["faces"]]
                if (
                    eq(min((lo[2] for lo, _ in bounds)), 0)
                    and eq(max((hi[2] for _, hi in bounds)), floor)
                    and eq(
                        sum((f["u"][1] - f["u"][0] for f in group["faces"])), math.tau
                    )
                    and (
                        not part.runs_line(
                            origin + p[0] * axes[0] + p[1] * axes[1],
                            z,
                            -0.1,
                            floor + 0.1,
                        )
                    )
                ):
                    found.append(p)
            return len(found) == len(targets) and all(
                (any((eq(p[0], t) and eq(p[1], 0) for p in found)) for t in targets)
            )

        def side():
            found = []
            for group in e.cyl_groups(part, 4, "int"):
                a = group["axis"]
                x, _, zloc = (a.p - origin) @ axes.T
                if not e.parallel(a.d, axes[1]) or not eq(x, 0) or (not eq(zloc, 11)):
                    continue
                bounds = [face_bounds(f, origin, axes) for f in group["faces"]]
                interval = (
                    min((lo[1] for lo, _ in bounds)),
                    max((hi[1] for _, hi in bounds)),
                )
                expected = ((-w / 2, -inside_w / 2), (inside_w / 2, w / 2))
                if any(
                    (
                        all((eq(t, u) for t, u in zip(interval, target)))
                        for target in expected
                    )
                ):
                    start = origin + 11 * z
                    filled = part.runs_line(start, axes[1], -w / 2 - 0.1, w / 2 + 0.1)
                    if len(filled) == 1 and any(
                        (
                            all((eq(t, u) for t, u in zip(filled[0], target)))
                            for target in expected
                        )
                    ):
                        found.append(a)
            return len(found) == 1

        def fillets():
            corners = set()
            for f in part.faces:
                if (
                    f["type"] != "cyl"
                    or f["kind"] != "ext"
                    or (not eq(f["r"], 2))
                    or (not e.parallel(f["dir"], z))
                ):
                    continue
                p = (f["loc"] - origin) @ axes.T
                lo, hi = face_bounds(f, origin, axes)
                if (
                    eq(abs(p[0]), l / 2 - 2)
                    and eq(abs(p[1]), w / 2 - 2)
                    and eq(lo[2], 0)
                    and eq(hi[2], h)
                    and eq(f["face"].Area(), math.pi * h)
                ):
                    corners.add((p[0] > 0, p[1] > 0))
            return len(corners) == 4

        def gland():

            def wall(d, kind):
                return any(
                    (
                        f["kind"] == kind
                        and eq(2 * f["r"], d)
                        and eq(face_bounds(f, origin, axes)[0][2], 0)
                        and eq(face_bounds(f, origin, axes)[1][2], 1)
                        for f in e._coaxial_faces(part, axis, "cyl")
                    )
                )

            return (
                wall(35, "int")
                and wall(29, "ext")
                and any(
                    (
                        f["normal"] @ z < -0.999
                        and eq((f["point"] - origin) @ z, 1)
                        and eq(f["face"].Area(), 96 * math.pi)
                        and (len(f["face"].Wires()) == 2)
                        for f in planes
                    )
                )
            )

        features = {
            "pair": lambda: floor_holes(5, (-15, 15)),
            "floor_hole": lambda: floor_holes(8, (0,)),
            "side": side,
            "fillet": fillets,
            "gland": gland,
        }
        return [bool(body), *(bool(features[name]()) for name in ROWS[case])]

    flipped = axes * np.array([[1], [-1], [-1]])
    candidates = (evaluate(origin, axes), evaluate(origin + h * axes[2], flipped))
    return [lambda result=result: result for result in max(candidates, key=sum)]
