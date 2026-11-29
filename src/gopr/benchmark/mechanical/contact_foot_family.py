"""Mechanical requirement checks and fixed case parameters."""

import math
from .contact_foot_specs import ROWS

STOCK = "contact_foot"
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    "body": (
        {"length": 66},
        {"boss": 40},
        {"height": 12},
        {"r": 19},
        {"rise": 5},
        {"cap_offset": 2},
    ),
    "gland": ({"mean": 30}, {"width": 4}, {"depth": 3}),
    "flat": ({"width": 6}, {"depth": 3}, {"offset": 1.5}),
    "square": ({"width": 12}, {"depth": 5}, {"offset": 2}),
    "counter": ({"d": 7}, {"depth": 7}, {"head": 13}, {"seat": 3}, {"offset": 2}),
    "blind": ({"d": 11}, {"depth": 6}, {"offset": 2}),
    "fixings": ({"d": 6}, {"pitch": 46}, {"blind": True}, {"single": True}),
    "fillet": ({"r": 3}, {"count": 3}),
}


def bind(case):
    roles = {"G01": "body", **ROWS[case]}
    FACTS[case] = tuple(roles)
    CONTROLS[case] = tuple(
        (
            (fact, {"override": (fact, p)})
            for fact, role in roles.items()
            for p in NEGATIVES[role]
        )
    )


for _case in ROWS:
    bind(_case)


def add_case(case, details):
    if (
        case in ROWS
        or not details
        or any((r not in NEGATIVES or r == "body" for r in details.values()))
    ):
        raise ValueError("Invalid isolated contact foot recipe")
    ROWS[case] = dict(sorted(details.items()))
    bind(case)


def checks(case, part):
    import numpy as np
    from .plate_checks import frame, measured_pocket
    from .prototype_checker import cylindrical_faces, evaluator, face_bounds

    e = evaluator()
    root, basis, dims = frame(part)
    planes = [f for f in part.faces if f["type"] == "plane"]

    def eq(a, b):
        return e.within(float(a), float(b))

    def match(a, b):
        return all((eq(x, y) for x, y in zip(a, b, strict=True)))

    def evaluate(origin, axes):
        x, y, z = axes
        line = e.Axis(origin, z)
        pos = lambda p: (np.asarray(p) - origin) @ axes.T
        bounds = lambda f: face_bounds(f, origin, axes)

        def band(face):
            lo, hi = bounds(face)
            return (lo[2], hi[2])

        def seen(d, kind, a, b):
            return any(
                (match(band(f), (a, b)) for f in cylindrical_faces(part, line, kind, d))
            )

        def floors(at):
            return [
                f
                for f in planes
                if f["normal"] @ z < -0.999 and eq(pos(f["point"])[2], at)
            ]

        def body():
            return (
                match(dims, (62, 46, 25))
                and bool(floors(0))
                and seen(42, "ext", 8, 18)
                and any(
                    (
                        f["type"] == "sphere"
                        and f["kind"] == "ext"
                        and eq(f["r"], 17)
                        and match(pos(f["centre"]), (0, 0, 8))
                        and eq(band(f)[0], 18)
                        for f in part.faces
                    )
                )
            )

        def underside_square():
            underside = axes * np.array([[1], [-1], [-1]])
            return any(
                (
                    v and match(v, (0, 0, 10, 10, 4))
                    for f in floors(4)
                    for v in (
                        measured_pocket(part, origin + 8 * z, underside, 8, f, 0),
                    )
                )
            )

        def bore(role):
            d, depth, entry = (6, 6, 2) if role == "counter" else (10, 5, 0)
            return (
                seen(d, "int", entry, depth)
                and (role != "counter" or seen(12, "int", 0, 2))
                and any(
                    (
                        eq(f["face"].Area(), math.pi * d * d / 4)
                        and match(pos(f["face"].Center().toTuple())[:2], (0, 0))
                        for f in floors(depth)
                    )
                )
            )

        def gland():
            return (
                seen(25, "ext", 0, 2)
                and seen(31, "int", 0, 2)
                and any((eq(f["face"].Area(), 84 * math.pi) for f in floors(2)))
            )

        def flat():
            return any(
                (
                    abs(f["normal"] @ z) < 0.001
                    and eq((f["point"] - origin) @ f["normal"], 19)
                    and match(band(f), (10.5, 15.5))
                    for f in planes
                )
            )

        def fillets():
            return (
                sum(
                    (
                        f["type"] == "cyl"
                        and f["kind"] == "ext"
                        and eq(f["r"], 2)
                        and e.parallel(f["dir"], z)
                        and match(tuple(map(abs, pos(f["loc"])[:2])), (29, 21))
                        and match(band(f), (0, 8))
                        and eq(f["face"].Area(), 8 * math.pi)
                        for f in part.faces
                    )
                )
                == 4
            )

        def fixings():
            found = []
            for g in e.cyl_groups(part, 5, "int"):
                ax = g["axis"]
                if not e.parallel(ax.d, z) or not any(
                    (match(band(f), (0, 8)) for f in g["faces"])
                ):
                    continue
                px, py, _ = pos(ax.p)
                if match((abs(px), py), (25, 0)) and (
                    not part.runs_line(origin + px * x + py * y, z, -0.1, 8.1)
                ):
                    found.append(px)
            return len(found) == 2 and match(sorted(found), (-25, 25))

        verifiers = {
            "square": underside_square,
            "counter": lambda: bore("counter"),
            "blind": lambda: bore("blind"),
            "flat": flat,
            "gland": gland,
            "fillet": fillets,
            "fixings": fixings,
        }
        return (bool(body()), *(bool(verifiers[r]()) for r in ROWS[case].values()))

    verdict = max(
        (
            evaluate(root, basis),
            evaluate(root + dims[2] * basis[2], basis * np.array([[1], [-1], [-1]])),
        ),
        key=sum,
    )
    return [lambda passed=passed: passed for passed in verdict]
