"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
import math
from .spline_family_specs import ROWS
from .thread_family import Blank, NEGATIVES as MACHINING_CONTROLS, machining_checks


@dataclass(frozen=True)
class SplinedStock:
    body: Blank
    count: int
    width: float
    root: float
    relief_width: float = 0
    relief_root: float = 0
    ranged: bool = False


STOCK = {
    "splined_arbor": SplinedStock(Blank(36, 78, 0, 20), 8, 4, 28, 4, 30),
    "spline_length_range": SplinedStock(Blank(34, 68, 0, 19), 10, 3, 28, 3, 27, True),
    "splined_collar": SplinedStock(Blank(58, 52, 0, 18, bore=30), 8, 3, 38),
}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    **MACHINING_CONTROLS,
    "body": (
        {"length_delta": 3},
        {"cosmetic": True},
        {"n_delta": -1},
        {"width_delta": 1},
        {"diameter_delta": 2},
        {"root_delta": 2},
        {"span_delta": -4},
        {"span_delta": 4},
    ),
    "relief": ({"width_delta": 1}, {"root_delta": 1}, {"gap": 2}),
}


def bind(case):
    _, roles = ROWS[case]
    fields = {"G01": "body", **roles}
    FACTS[case] = tuple(fields)
    CONTROLS[case] = tuple(
        (
            (fact, {"override": (fact, p)})
            for fact, role in fields.items()
            for p in NEGATIVES[role]
        )
    )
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
        raise ValueError("Invalid isolated spline recipe")
    ROWS[case] = (stock, dict(sorted(roles.items())))
    bind(case)


def checks(case, part):
    from .prototype_checker import axis_span, cylindrical_faces, evaluator

    stock, roles = ROWS[case]
    spec = STOCK[stock]
    b = spec.body
    e = evaluator()

    def eq(a, v):
        return e.within(float(a), float(v))

    def measure(part, axis, end, sign):
        wanted = spec.count
        root = spec.root
        if b.bore:
            walls = cylindrical_faces(part, axis, "int", root)
            if not walls or not cylindrical_faces(part, axis, "int", b.bore):
                return None
            roots = [e._cyl_interval(axis, f) for f in walls]
            if not all(
                (
                    any((eq(t, end) for t in interval))
                    and eq(interval[1] - interval[0], b.span)
                    for interval in roots
                )
            ):
                return None
            actual = b.span
            radius = (b.bore + root) / 4
        else:
            ends = [
                axis_span(axis, f)
                for f in part.faces
                if f["type"] == "plane" and abs(f["normal"] @ axis.d) < 0.001
            ]
            flanks = [t - a for a, t in ends if eq(a, end) or eq(t, end)]
            if len(flanks) != 2 * wanted or not all((eq(flanks[0], w) for w in flanks)):
                return None
            actual = flanks[0]
            legal_length = (
                16 - e.LIN <= actual <= 22 + e.LIN
                if spec.ranged
                else eq(actual, b.span)
            )
            if not legal_length:
                return None
            radius = (b.diameter + root) / 4
        if (
            len(e._plane_pairs(part, spec.width, "void" if b.bore else "material"))
            < wanted
        ):
            return None
        z = end - sign * actual / 2
        intervals = sorted(part.runs_circle(axis, z, radius))
        if len(intervals) != wanted:
            return None
        arcs = intervals
        if b.bore:
            arcs = [
                (s, t)
                for (_, s), (t, _) in zip(intervals, intervals[1:] + intervals[:1])
            ]
        centroids = []
        for a, t in arcs:
            opening = (t - a) % math.tau
            if not eq(2 * radius * math.sin(opening / 2), spec.width):
                return None
            centroids.append((a + opening / 2) % math.tau)
        centroids.sort()
        adjacent = list(zip(centroids, centroids[1:] + centroids[:1]))
        if not all(
            (eq(math.degrees((t - a) % math.tau), 360 / wanted) for a, t in adjacent)
        ):
            return None
        off = 2 * e.LIN
        if b.bore:
            if not all(
                (
                    not part.inside(axis.point(z, root / 2 - off, q))
                    and part.inside(axis.point(z, root / 2 + off, q))
                    for q in centroids
                )
            ):
                return None
        else:
            if not all(
                (part.inside(axis.point(z, b.diameter / 2 - off, q)) for q in centroids)
            ):
                return None
            gaps = [(a + (t - a) % math.tau / 2) % math.tau for a, t in adjacent]
            if not all(
                (
                    part.inside(axis.point(z, root / 2 - off, q))
                    and (not part.inside(axis.point(z, root / 2 + off, q)))
                    for q in gaps
                )
            ):
                return None
        return actual

    return machining_checks(
        part,
        b,
        roles,
        spline=measure,
        relief_dims=(spec.relief_width, spec.relief_root),
        blind_depth=10 if spec.ranged else 14,
        locating_pcd=44,
    )
