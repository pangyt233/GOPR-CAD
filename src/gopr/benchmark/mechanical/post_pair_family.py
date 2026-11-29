"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
from itertools import product
import math
from .post_pair_specs import ROWS


@dataclass(frozen=True)
class Blank:
    foot: tuple
    kind: str | tuple
    spacing: float
    posts: tuple
    fixing_pitch: tuple
    round_at_positive_x: bool = False

    def operation(self, index):
        return self.kind if isinstance(self.kind, str) else self.kind[index]

    def stations(self, change=0):
        sign = 1 if self.round_at_positive_x else -1
        return (sign * (self.spacing + change) / 2, -sign * (self.spacing + change) / 2)

    @property
    def keyed(self):
        return self.posts[0] != self.posts[1]


STOCK = {
    "asym_bosses": Blank((108, 72, 12), "cylinder", 56, ((34, 20), (24, 30)), (88, 54)),
    "two_post_bridge": Blank(
        (110, 68, 12), "block", 58, ((22, 36, 30), (22, 36, 30)), (90, 50)
    ),
    "double_boss_pedestal": Blank(
        (110, 64, 10), "cylinder", 54, ((30, 26), (30, 26)), (92, 44)
    ),
    "offset_locator": Blank(
        (100, 60, 10),
        ("cylinder", "block"),
        44,
        ((26, 18), (22, 22, 24)),
        (80, 42),
        True,
    ),
}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    "body": ({"length": 4}, {"spacing": 4}, {"raise": 3}, {"size": 4}),
    "round_corners": ({"r": 3}, {"count": 3}),
    "rebate": ({"width": 7}, {"depth": 5}),
    "fixings": ({"d": 7}, {"pitch": 4}, {"single": True}, {"blind": True}),
    "top_recess": ({"length": 14}, {"depth": 4}, {"offset": 4}, {"rotate": True}),
    "under_recess": ({"length": 14}, {"depth": 4}, {"offset": 4}, {"wrong_host": True}),
    "under_blind": ({"d": 13}, {"depth": 5}, {"offset": 4}, {"wrong_host": True}),
    "cross_slot": (
        {"length": 20},
        {"width": 7},
        {"offset": 4},
        {"rotate": True},
        {"blind": True},
    ),
    "side_slots": (
        {"length": 18},
        {"width": 7},
        {"offset": 4},
        {"single": True},
        {"blind": True},
    ),
    "through_pair": ({"d": 11}, {"blind": True}, {"single": True}),
    "mixed_square": (
        {"length": 14},
        {"depth": 7},
        {"d": 7},
        {"other_depth": 8},
        {"swap": True},
    ),
    "mixed": (
        {"d": 11},
        {"other_d": 9},
        {"other_depth": 8},
        {"blind": True},
        {"swap": True},
    ),
    "mixed_blind": (
        {"d": 9},
        {"depth": 10},
        {"other_d": 13},
        {"other_depth": 10},
        {"single": True},
    ),
    "ported": (
        {"d": 13},
        {"radial_d": 5},
        {"height": 3},
        {"blind": True},
        {"pierce": True},
        {"other_hole": True},
    ),
}
INTERCHANGEABLE = {"mixed", "mixed_square", "mixed_blind", "ported"}


def bind(case):
    stock, roles = ROWS[case]
    all_roles = {"G01": "body", **roles}
    FACTS[case] = tuple(all_roles)
    CONTROLS[case] = tuple(
        (
            (f, {"override": (f, p)})
            for f, r in all_roles.items()
            for p in NEGATIVES[r]
            if not p.get("swap") or STOCK[stock].keyed
        )
    )
    if not STOCK[stock].keyed and INTERCHANGEABLE.intersection(roles.values()):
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
        raise ValueError("Invalid isolated paired-post recipe")
    ROWS[case] = (stock, dict(sorted(roles.items())))
    bind(case)


def recess_spec(role):
    return {
        "top_recess": (12, 16, 3, True),
        "under_recess": (12, 12, 3, False),
        "under_blind": (0, 0, 4, False),
    }[role]


def holes(pitch):
    return [(i * pitch[0] / 2, j * pitch[1] / 2) for i, j in product((-1, 1), repeat=2)]


def checks(case, part):
    import cadquery as cq
    import numpy as np
    from .plate_checks import frame, measured_pocket
    from .prototype_checker import evaluator, face_bounds

    e = evaluator()
    stock, roles = ROWS[case]
    b = STOCK[stock]
    root, basis, dims = frame(part)
    length, width, thick = b.foot
    centers = b.stations()
    tops = tuple((thick + post[-1] for post in b.posts))
    planes = [f for f in part.faces if f["type"] == "plane"]

    def eq(actual, wanted):
        return e.within(float(actual), float(wanted))

    def match(actual, wanted):
        return all((eq(a, v) for a, v in zip(actual, wanted, strict=True)))

    def evaluate(origin, axes):
        x, y, z = axes
        coordinates = lambda point: (np.asarray(point) - origin) @ axes.T
        bounds = lambda f: face_bounds(f, origin, axes)

        def band(f):
            lo, hi = bounds(f)
            return (lo[2], hi[2])

        def plane(sign, level):
            return [
                f
                for f in planes
                if f["normal"] @ z * sign > 0.999
                and eq(coordinates(f["point"])[2], level)
            ]

        def center_groups(d, kind, x0, y0=0):
            line = e.Axis(origin + x0 * x + y0 * y, z)
            return [
                g
                for g in e.cyl_groups(part, d, kind)
                if line.coaxial(g["axis"].p, g["axis"].d)
            ]

        def cylinder(d, kind, at, lo, hi, pitch_y=0):
            for g in center_groups(d, kind, at, pitch_y):
                ranges = [band(f) for f in g["faces"]]
                if match(
                    (min((a for a, _ in ranges)), max((t for _, t in ranges))), (lo, hi)
                ):
                    return True
            return False

        def post(i):
            cx = centers[i]
            if b.operation(i) == "cylinder":
                return cylinder(b.posts[i][0], "ext", cx, thick, tops[i])
            a, w, h = b.posts[i]
            for index, size in enumerate((a, w)):
                other = 1 - index
                for sign in (-1, 1):
                    pos = (cx if index == 0 else 0) + sign * size / 2
                    expected_span = w if index == 0 else a
                    expected_center = 0 if index == 0 else cx
                    for f in planes:
                        if f["normal"] @ axes[index] * sign < 0.999 or not eq(
                            coordinates(f["point"])[index], pos
                        ):
                            continue
                        lo, hi = bounds(f)
                        if (
                            match((lo[2], hi[2]), (thick, thick + h))
                            and eq(hi[other] - lo[other], expected_span)
                            and eq((hi[other] + lo[other]) / 2, expected_center)
                        ):
                            break
                    else:
                        return False
            return True

        def body():
            return (
                match(dims, (length, width, max(tops)))
                and bool(plane(-1, 0))
                and bool(plane(1, thick))
                and post(0)
                and post(1)
            )

        def through(d, px, py, height):
            return cylinder(d, "int", px, 0, height, py) and (
                not part.runs_line(origin + px * x + py * y, z, -0.05, height + 0.05)
            )

        def hole_floor(d, px, level, sign):
            return any(
                (
                    match(
                        (
                            *coordinates(f["face"].Center().toTuple())[:2],
                            f["face"].Area(),
                        ),
                        (px, 0, math.pi * d * d / 4),
                    )
                    for f in plane(sign, level)
                )
            )

        def top_blind(i, d, depth):
            floor = tops[i] - depth
            return cylinder(d, "int", centers[i], floor, tops[i]) and hole_floor(
                d, centers[i], floor, 1
            )

        def under_blind():
            return cylinder(12, "int", 0, 0, 4) and hole_floor(12, 0, 4, -1)

        def rectangle(l, w, d, top, px=0):
            if not top:
                frame0 = axes * np.array([[1], [-1], [-1]])
                corner = origin + thick * z
                height, options = (thick, plane(-1, d))
            else:
                frame0, corner = (axes, origin)
                height, options = (top, plane(1, top - d))
            return any(
                (
                    v and match(v, (px, 0, l, w, d))
                    for f in options
                    for v in (measured_pocket(part, corner, frame0, height, f, 0),)
                )
            )

        def pocket(role):
            l, w, d, top = recess_spec(role)
            return rectangle(l, w, d, thick if top else 0)

        def fixings():
            targets = holes(b.fixing_pitch)
            return all((through(6, px, py, thick) for px, py in targets))

        def rounds():
            corners = set()
            for f in part.faces:
                if (
                    f["type"] != "cyl"
                    or f["kind"] != "ext"
                    or (not eq(f["r"], 2))
                    or (not e.parallel(f["dir"], z))
                ):
                    continue
                px, py, _ = coordinates(f["loc"])
                if match((abs(px), abs(py)), (length / 2 - 2, width / 2 - 2)) and match(
                    band(f), (0, thick)
                ):
                    corners.add((px > 0, py > 0))
            return len(corners) == 4

        def rebate():
            for f in plane(1, thick - 3):
                lo, hi = bounds(f)
                if (
                    match((hi[0] - lo[0], hi[1] - lo[1]), (length, 5))
                    and any((eq(abs(w), width / 2) for w in (lo[1], hi[1])))
                    and eq(f["face"].Area(), length * 5)
                ):
                    return True
            return False

        def slot(role):
            transverse = role == "cross_slot"
            expected = (
                [(0, s) for s in (-6, 6)]
                if transverse
                else list(product((-5, 5), (-24, 24)))
            )
            target = []
            for g in e.cyl_groups(part, 6, "int"):
                a = g["axis"]
                if not e.parallel(a.d, z) or not eq(
                    sum((f["u"][1] - f["u"][0] for f in g["faces"])), math.pi
                ):
                    continue
                if any((match(band(f), (0, thick)) for f in g["faces"])):
                    target.append(coordinates(a.p)[:2])
            if len(target) != len(expected) or not all(
                (any((match(p, v) for p in target)) for v in expected)
            ):
                return False
            long_axis = int(transverse)
            short = 1 - long_axis
            stations = (0,) if transverse else (-24, 24)
            half = 6 if transverse else 5
            for u, side in product(stations, (-1, 1)):
                if not any(
                    (
                        f["normal"] @ axes[short] * side < -0.999
                        and match(
                            (
                                coordinates(f["point"])[short],
                                bounds(f)[0][long_axis],
                                bounds(f)[1][long_axis],
                                *band(f),
                            ),
                            (u + 3 * side, -half, half, 0, thick),
                        )
                        for f in planes
                    )
                ):
                    return False
            return all(
                (
                    not part.runs_line(
                        origin + u * (x if transverse else y), z, -0.05, thick + 0.05
                    )
                    for u in stations
                )
            )

        def paired_through():
            d = 10 if stock == "double_boss_pedestal" else 8
            return all((through(d, px, 0, tops[i]) for i, px in enumerate(centers)))

        def ported():
            r = 15
            if not through(12, centers[0], 0, tops[0]):
                return False
            loc = origin + centers[0] * x + (thick + b.posts[0][-1] / 2) * z
            ports = []
            for g in e.cyl_groups(part, 4, "int"):
                line = g["axis"]
                if abs(line.d @ z) > 0.001 or not match(
                    coordinates(line.p)[2:], (thick + b.posts[0][-1] / 2,)
                ):
                    continue
                if e.lines_dist(loc, z, line.p, line.d) > e.LIN:
                    continue
                filled = part.runs_line(loc, line.d, -r - 0.05, r + 0.05)
                if len(filled) == 1 and any(
                    (match(filled[0], span) for span in ((-r, -6), (6, r)))
                ):
                    ports.append(line)
            if len(ports) != 1:
                return False
            start = origin + centers[1] * x + (thick + 0.01) * z
            check = cq.Solid.makeCylinder(
                r - 0.01, b.posts[1][-1] - 0.02, tuple(start), tuple(z)
            )
            return eq(part.shape.intersect(check).Volume(), check.Volume())

        verifiers = {
            "rebate": rebate,
            "round_corners": rounds,
            "fixings": fixings,
            "top_recess": lambda: pocket("top_recess"),
            "under_recess": lambda: pocket("under_recess"),
            "under_blind": under_blind,
            "through_pair": paired_through,
            "cross_slot": lambda: slot("cross_slot"),
            "side_slots": lambda: slot("side_slots"),
            "mixed": lambda: through(10, centers[0], 0, tops[0])
            and top_blind(1, 8, 10),
            "mixed_square": lambda: rectangle(12, 12, 6, tops[0], centers[0])
            and top_blind(1, 6, 10),
            "mixed_blind": lambda: top_blind(0, 8, 12) and top_blind(1, 12, 8),
            "ported": ported,
        }
        result = (bool(body()), *(bool(verifiers[role]()) for role in roles.values()))
        return (b.keyed and post(0) and post(1), result)

    options = []
    for flip in (False, True):
        origin = root + (dims[2] * basis[2] if flip else 0)
        axes = basis * np.array([[1], [-1], [-1]]) if flip else basis
        options.extend(
            (
                evaluate(origin, axes),
                evaluate(origin, axes * np.array([[-1], [-1], [1]])),
            )
        )
    score = max(options, key=lambda item: (item[0], sum(item[1])))[1]
    return [lambda valid=valid: valid for valid in score]
