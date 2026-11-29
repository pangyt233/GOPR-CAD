"""Mechanical requirement checks and fixed case parameters."""

from itertools import product
import math
from .housing_specs import ROWS

STOCK = "instrument_housing"
FACTS = {}
CONTROLS = {}
NEGATIVES = {
    "body": (
        {"length": 98},
        {"cavity_length": 44},
        {"floor": 14},
        {"offset": 3},
        {"inner_radius": 2},
    ),
    "floor_pair": ({"d": 7}, {"pitch": 20}, {"blind": True}, {"single": True}),
    "floor_blind": ({"d": 9}, {"depth": 8}, {"offset": 3}, {"through": True}),
    "floor_through": ({"d": 9}, {"blind": True}, {"offset": 3}),
    "side_port": (
        {"d": 7},
        {"height": 21},
        {"offset": 3},
        {"blind": True},
        {"through": True},
    ),
    "cross_ports": (
        {"d": 6},
        {"height": 21},
        {"single": True},
        {"blind": True},
        {"through": True},
    ),
    "side_pair": (
        {"d": 6},
        {"height": 20},
        {"pitch": 16},
        {"single": True},
        {"blind": True},
        {"through": True},
    ),
    "rim_counter": (
        {"d": 7},
        {"pitch": 76},
        {"seat_depth": 4},
        {"seat_d": 12},
        {"blind": True},
    ),
    "rim_four": ({"d": 7}, {"pitch": 74}, {"blind": True}, {"single": True}),
    "under_pocket": ({"length": 20}, {"depth": 6}, {"offset": 31}),
    "rim_rebate": ({"width": 7}, {"depth": 5}, {"length": 92}),
    "edge_round": ({"radius": 4}, {"count": 3}),
}


def bind(case):
    details = ROWS[case]
    FACTS[case] = ("G01", *details)
    CONTROLS[case] = tuple(
        (
            (fact, {"override": (fact, params)})
            for fact, role in {"G01": "body", **details}.items()
            for params in NEGATIVES[role]
        )
    )


for _case in ROWS:
    bind(_case)


def add_case(case, details):
    if (
        case in ROWS
        or not details
        or any((role not in NEGATIVES or role == "body" for role in details.values()))
    ):
        raise ValueError("Invalid isolated housing recipe")
    ROWS[case] = dict(sorted(details.items()))
    bind(case)


def floor_layout(role, pitch=24, offset=0):
    return (
        [(x, 0) for x in (-pitch / 2, pitch / 2)]
        if role == "floor_pair"
        else [(offset, 0)]
    )


def rim_layout(role, pitch=78):
    return list(
        product((-pitch / 2, pitch / 2), (-25, 25) if role == "rim_four" else (0,))
    )


def checks(case, part):
    import numpy as np
    from .plate_checks import frame, measured_pocket
    from .prototype_checker import evaluator, face_bounds

    e = evaluator()
    root, basis, dims = frame(part)
    l, w, h = dims
    planes = [f for f in part.faces if f["type"] == "plane"]

    def eq(a, b):
        return e.within(float(a), float(b))

    def match(actual, expected):
        return all((eq(a, b) for a, b in zip(actual, expected, strict=True)))

    def evaluate(origin, axes):
        x, y, z = axes

        def coords(p):
            return (p - origin) @ axes.T

        def bounds(f):
            return face_bounds(f, origin, axes)

        def levels(level, sign=1):
            return [
                f
                for f in planes
                if f["normal"] @ z * sign > 0.999 and eq(coords(f["point"])[2], level)
            ]

        def body():
            if not match(dims, (96, 66, 32)) or not levels(0, -1):
                return False
            return any(
                (
                    actual and match(actual, (0, 0, 48, 32, 16))
                    for f in levels(16)
                    for actual in (measured_pocket(part, origin, axes, h, f, 0),)
                )
            )

        def barrels(dimension, index):
            for group in e.cyl_groups(part, dimension, "int"):
                ax = group["axis"]
                if not e.parallel(ax.d, axes[index]):
                    continue
                sweeps = [f["u"][1] - f["u"][0] for f in group["faces"]]
                if not (eq(max(sweeps), math.tau) or eq(sum(sweeps), math.tau)):
                    continue
                spans = [bounds(f) for f in group["faces"]]
                yield (
                    coords(ax.p),
                    (
                        min((lo[index] for lo, _ in spans)),
                        max((hi[index] for _, hi in spans)),
                    ),
                )

        def vertical(d, low, high):
            return [p[:2] for p, span in barrels(d, 2) if match(span, (low, high))]

        def contains_targets(points, targets):
            targets = list(targets)
            return len(points) == len(targets) and all(
                (any((match(p, t) for p in points)) for t in targets)
            )

        def passage(px, py, start, end):
            return not part.runs_line(
                origin + px * x + py * y, z, start + 0.02, end - 0.02
            )

        def floor_hole(role):
            low = 10 if role == "floor_blind" else 0
            points = floor_layout(role)
            if not contains_targets(
                vertical(6 if role == "floor_pair" else 8, low, 16), points
            ):
                return False
            if role == "floor_blind":
                return any(
                    (
                        eq(f["face"].Area(), 16 * math.pi)
                        and match(
                            coords(np.asarray(f["face"].Center().toTuple()))[:2], (0, 0)
                        )
                        for f in levels(low)
                    )
                )
            return all((passage(px, py, 0, 16) for px, py in points))

        def rim(role):
            targets = rim_layout(role)
            stepped = role == "rim_counter"
            return (
                contains_targets(vertical(6, 0, 29 if stepped else 32), targets)
                and (not stepped or contains_targets(vertical(11, 29, 32), targets))
                and all((passage(px, py, 0, 32) for px, py in targets))
            )

        def entry(d, index, stations, height):
            half, inner = (33, 16) if index else (48, 24)
            other = 1 - index
            matches = []
            side_ranges = ((-half, -inner), (inner, half))
            for p, span in barrels(d, index):
                if not eq(p[2], height) or not any((eq(p[other], s) for s in stations)):
                    continue
                for side, wall in enumerate(side_ranges):
                    if not match(span, wall):
                        continue
                    center = origin + axes[other] * p[other] + z * height
                    if part.runs_line(
                        center, axes[index], wall[0] + 0.02, wall[1] - 0.02
                    ):
                        continue
                    opposite = (
                        (half - 1, half + 0.1)
                        if side == 0
                        else (-half - 0.1, -half + 1)
                    )
                    filled = part.runs_line(center, axes[index], *opposite)
                    expected = (half - 1, half) if side == 0 else (-half, -half + 1)
                    if len(filled) == 1 and match(filled[0], expected):
                        matches.append((side, p[other]))
            return (
                len(matches) == len(stations)
                and len({s for s, _ in matches}) == 1
                and all((any((eq(t, p) for _, p in matches)) for t in stations))
            )

        def under_pocket():
            lower_frame = axes * np.array([[1], [-1], [-1]])
            for f in levels(4, -1):
                actual = measured_pocket(part, origin + h * z, lower_frame, h, f, 0)
                if actual and match((abs(actual[0]), *actual[1:]), (34, 0, 18, 12, 4)):
                    return True
            return False

        def rebate():
            for f in levels(29):
                lo, hi = bounds(f)
                if (
                    eq(hi[0] - lo[0], 96)
                    and eq(hi[1] - lo[1], 5)
                    and any((eq(abs(v), 33) for v in (lo[1], hi[1])))
                    and eq(f["face"].Area(), 480)
                ):
                    return True
            return False

        def rounding():
            corners = set()
            for f in part.faces:
                if (
                    f["type"] != "cyl"
                    or f["kind"] != "ext"
                    or (not eq(f["r"], 3))
                    or (not e.parallel(f["dir"], z))
                ):
                    continue
                px, py, _ = coords(f["loc"])
                lo, hi = bounds(f)
                if match((abs(px), abs(py), lo[2], hi[2]), (45, 30, 0, 32)) and eq(
                    f["face"].Area(), 48 * math.pi
                ):
                    corners.add((px > 0, py > 0))
            return len(corners) == 4

        verification = {
            "side_port": lambda: entry(6, 1, (0,), 24),
            "side_pair": lambda: entry(5, 1, (-10, 10), 23),
            "cross_ports": lambda: entry(5, 1, (0,), 24) and entry(7, 0, (0,), 24),
            "under_pocket": under_pocket,
            "rim_rebate": rebate,
            "edge_round": rounding,
        }
        ans = [bool(body())]
        for role in ROWS[case].values():
            if role.startswith("floor_"):
                result = floor_hole(role)
            elif role in ("rim_counter", "rim_four"):
                result = rim(role)
            else:
                result = verification[role]()
            ans.append(bool(result))
        return ans

    results = (
        evaluate(root, basis),
        evaluate(root + h * basis[2], basis * np.array([[1], [-1], [-1]])),
    )
    return [lambda valid=valid: valid for valid in max(results, key=sum)]
