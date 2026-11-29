"""Mechanical requirement checks and fixed case parameters."""

import math
from .angle_support_specs import ROWS

STOCK = "angle_support"
FACTS = {}
CONTROLS = {}
NEGATIVES = {
    "body": (
        {"length": 94},
        {"wall_height": 44},
        {"wall_width": 58},
        {"wall_thickness": 8},
    ),
    "rib_pair": (
        {"run": 22},
        {"rise": 21},
        {"thickness": 4},
        {"spacing": 40},
        {"single": True},
    ),
    "rib_center": ({"run": 21}, {"rise": 20}, {"thickness": 5}, {"offset": 3}),
    "upright_pocket": ({"width": 22}, {"depth": 6}, {"height": 40}, {"inside": True}),
    "base_fix": (
        {"d": 8},
        {"pitch": 28},
        {"position": 27},
        {"blind": True},
        {"single": True},
    ),
    "base_slot": (
        {"length": 22},
        {"width": 8},
        {"position": 22},
        {"blind": True},
        {"longitudinal": True},
    ),
    "wall_cs": (
        {"d": 11},
        {"height": 42},
        {"seat": 17},
        {"inside": True},
        {"angle": 100},
        {"blind": True},
    ),
    "wall_hole": ({"d": 13}, {"height": 41}, {"offset": 3}, {"blind": True}),
    "wall_pair": (
        {"d": 7},
        {"height": 42},
        {"pitch": 24},
        {"blind": True},
        {"single": True},
    ),
    "under_pocket": ({"length": 22}, {"depth": 5}, {"position": 8}, {"top": True}),
    "base_cs": (
        {"d": 7},
        {"pitch": 26},
        {"position": 25},
        {"seat": 11},
        {"angle": 110},
        {"blind": True},
    ),
}


def bind(case):
    details = ROWS[case]
    FACTS[case] = ("G01", *details)
    CONTROLS[case] = tuple(
        (
            (fact, {"override": (fact, option)})
            for fact, role in {"G01": "body", **details}.items()
            for option in NEGATIVES[role]
        )
    )


for _case in ROWS:
    bind(_case)


def add_case(case, details):
    if (
        case in ROWS
        or not details
        or any((k not in NEGATIVES or k == "body" for k in details.values()))
    ):
        raise ValueError("Invalid or duplicate isolated angle support recipe")
    ROWS[case] = dict(sorted(details.items()))
    bind(case)


def rib_spec(role):
    return (25, 24, 5, (-22, 22)) if role == "rib_pair" else (24, 22, 6, (0,))


def fixing_spec(role):
    return (7, 30, 32) if role == "base_fix" else (6, 29, 30)


def wall_spec(role):
    return {"wall_cs": (10, 46, 0), "wall_hole": (14, 45, 0), "wall_pair": (6, 46, 28)}[
        role
    ]


def checks(case, part):
    import numpy as np
    from .plate_checks import frame, measured_pocket
    from .prototype_checker import evaluator, face_bounds

    e = evaluator()
    origin, basis, dims = frame(part)
    planes = [f for f in part.faces if f["type"] == "plane"]

    def eq(a, b):
        return e.within(float(a), float(b))

    def match(values, wanted):
        return all((eq(a, b) for a, b in zip(values, wanted, strict=True)))

    def evaluate(root, axes):
        x, y, z = axes
        local = lambda p: (np.asarray(p) - root) @ axes.T
        bounds = lambda f: face_bounds(f, root, axes)

        def plane(direction, level, index):
            return [
                f
                for f in planes
                if f["normal"] @ axes[index] * direction > 0.999
                and eq(local(f["point"])[index], level)
            ]

        def body():
            if (
                not match(dims, (90, 64, 58))
                or not plane(-1, 0, 2)
                or (not plane(1, 10, 2))
            ):
                return False
            for a, b in ((-45, -1), (-35, 1)):
                if not any(
                    (
                        match((lo[1], hi[1], hi[2]), (-32, 32, 58))
                        for f in plane(b, a, 0)
                        for lo, hi in (bounds(f),)
                    )
                ):
                    return False
            return True

        def ribs(role):
            run, rise, thick, sites = rib_spec(role)
            positions = []
            for f in planes:
                if abs(f["normal"] @ y) < 0.999:
                    continue
                pts = [local(v.toTuple()) for v in f["face"].Vertices()]
                if len(pts) != 3:
                    continue
                lo, hi = (np.min(pts, axis=0), np.max(pts, axis=0))
                if match(
                    (lo[0], hi[0], lo[2], hi[2]), (-35, -35 + run, 10, 10 + rise)
                ) and all(
                    (
                        any((match((u, w), p) for u, _, w in pts))
                        for p in ((-35, 10), (-35 + run, 10), (-35, 10 + rise))
                    )
                ):
                    positions.append(lo[1])
            nominal = [y + a * thick / 2 for y in sites for a in (-1, 1)]
            return len(positions) == len(nominal) and match(sorted(positions), nominal)

        def holes(d, index, start, end, stations, head=None):
            group_matches = []
            other = [j for j in range(3) if j != index]
            for group in e.cyl_groups(part, d, "int"):
                ax = group["axis"]
                if not e.parallel(ax.d, axes[index]):
                    continue
                p = local(ax.p)
                spans = [bounds(f) for f in group["faces"]]
                if not match(
                    (
                        min((lo[index] for lo, _ in spans)),
                        max((hi[index] for _, hi in spans)),
                    ),
                    (start, end),
                ):
                    continue
                if not eq(
                    sum((f["u"][1] - f["u"][0] for f in group["faces"])), math.tau
                ):
                    continue
                side = root + sum((p[j] * axes[j] for j in other))
                wall = (0, 10) if index == 2 else (-45, -35)
                if part.runs_line(side, axes[index], wall[0] + 0.02, wall[1] - 0.02):
                    continue
                if head:
                    limit, size, depth = head
                    good = False
                    for f in e._coaxial_faces(part, ax, "cone"):
                        if f["kind"] != "int" or not eq(f["semi"], 45):
                            continue
                        lo, hi = bounds(f)
                        apex = local(f["apex"])[index]
                        radii = sorted((abs(lo[index] - apex), abs(hi[index] - apex)))
                        if (
                            match(radii, (d / 2, size / 2))
                            and eq(hi[index] - lo[index], depth)
                            and eq(hi[index] if index == 2 else lo[index], limit)
                        ):
                            good = True
                    if not good:
                        continue
                group_matches.append(tuple((p[j] for j in other)))
            return len(group_matches) == len(stations) and all(
                (
                    any((match(pair, target) for pair in group_matches))
                    for target in stations
                )
            )

        def fixings(role):
            d, px, pitch = fixing_spec(role)
            head = (10, 12, 3) if role == "base_cs" else None
            return holes(
                d, 2, 0, 7 if head else 10, [(px, -pitch / 2), (px, pitch / 2)], head
            )

        def wall_holes(role):
            d, zloc, pitch = wall_spec(role)
            head = (-45, 18, 4) if role == "wall_cs" else None
            stations = (-pitch / 2, pitch / 2) if pitch else (0,)
            return holes(
                d, 0, -41 if head else -45, -35, [(y, zloc) for y in stations], head
            )

        def slot():
            caps = []
            for group in e.cyl_groups(part, 7, "int"):
                a = group["axis"]
                if not e.parallel(a.d, z) or not eq(
                    sum((f["u"][1] - f["u"][0] for f in group["faces"])), math.pi
                ):
                    continue
                spans = [bounds(f) for f in group["faces"]]
                if match(
                    (min((lo[2] for lo, _ in spans)), max((hi[2] for _, hi in spans))),
                    (0, 10),
                ):
                    caps.append(local(a.p)[:2])
            if len(caps) != 2 or not all(
                (any((match(p, (25, t)) for p in caps)) for t in (-8.5, 8.5))
            ):
                return False
            return all(
                (
                    any(
                        (
                            match(
                                (*bounds(f)[0][1:], *bounds(f)[1][1:]),
                                (-8.5, 0, 8.5, 10),
                            )
                            for f in plane(-s, 25 + 3.5 * s, 0)
                        )
                    )
                    for s in (-1, 1)
                )
            )

        def pocket(role):
            if role == "under_pocket":
                p0 = root + 10 * z
                frame0 = axes * np.array([[1], [-1], [-1]])
                options = plane(-1, 3, 2)
                surface, wanted = (10, (5, 0, 20, 12, 3))
            else:
                p0 = root - 35 * x + 34 * z
                frame0 = np.array([y, -z, -x])
                options = plane(-1, -41, 0)
                surface, wanted = (10, (0, -9, 20, 12, 4))
            return any(
                (
                    v and match(v, wanted)
                    for f in options
                    for v in (measured_pocket(part, p0, frame0, surface, f, 0),)
                )
            )

        roles = {"body": body}
        for role in ROWS[case].values():
            verify = (
                ribs
                if role.startswith("rib_")
                else (
                    fixings
                    if role in ("base_fix", "base_cs")
                    else wall_holes if role.startswith("wall_") else pocket
                )
            )
            roles[role] = (
                slot
                if role == "base_slot"
                else lambda role=role, verify=verify: verify(role)
            )
        return [bool(roles[role]()) for role in ("body", *ROWS[case].values())]

    results = []
    for flip in (False, True):
        point = origin + (dims[2] * basis[2] if flip else 0)
        axes = basis * np.array([[1], [-1], [-1]]) if flip else basis
        results.extend(
            (evaluate(point, axes), evaluate(point, axes * np.array([[-1], [-1], [1]])))
        )
    return [lambda valid=valid: valid for valid in max(results, key=sum)]
