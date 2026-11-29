"""Mechanical requirement checks and fixed case parameters."""

import math
from .axial_checks import flats
from .lathe_designs import STOCK
from .prototype_checker import (
    axial_body,
    axis_span,
    cylindrical_faces,
    evaluator,
    groove_intervals,
    nominal,
    stock,
)


def checks_for(task, part):
    e = evaluator()
    d, h = STOCK[task]
    axis = e.axis_of(part, stock(d))
    ends = part.span(axis)
    body = lambda: axial_body(part, d, h)
    same = lambda a, b: e.within(float(a), b)
    if task == "T01":
        groove = lambda: list(groove_intervals(part, axis, 38, 5, 14))

        def drilling():
            for f in cylindrical_faces(part, axis, "ext", 38):
                lo, hi = e._cyl_interval(axis, f)
                near = min(ends, key=lambda t: abs(t - (lo + hi) / 2))
                side, sign = ("min", 1) if near == ends[0] else ("max", -1)
                if not nominal(
                    part, "end_cyl", axis=stock(d), d=12, end=side, length=20
                ):
                    continue
                for cone in e._coaxial_faces(part, axis, "cone"):
                    if cone["kind"] != "int" or not e.within(
                        cone["semi"] * 2, 120, e.ANG
                    ):
                        continue
                    if same(
                        min((sign * (q - near) for q in axis_span(axis, cone))), 20
                    ) and same(
                        sign * (axis.t(cone["apex"]) - near),
                        20 + 6 / math.tan(math.radians(60)),
                    ):
                        return True
            return False

        return [body, lambda: bool(groove()), drilling]
    if task == "T09":
        return [
            body,
            lambda: flats(part, d, 4, 20),
            lambda: bool(list(groove_intervals(part, axis, 39, 4, 8))),
        ]

    def gland():
        for sign, edge in zip((1, -1), ends):
            if not all(
                (
                    any(
                        (
                            same(b - a, 2.5) and same(a if sign == 1 else b, edge)
                            for f in cylindrical_faces(part, axis, kind, diameter)
                            for a, b in (e._cyl_interval(axis, f),)
                        )
                    )
                    for kind, diameter in (("ext", 46), ("int", 54))
                )
            ):
                continue
            if any(
                (
                    f["type"] == "plane"
                    and same(axis.t(f["point"]), edge + sign * 2.5)
                    and same(f["face"].Area(), math.pi * (27**2 - 23**2))
                    for f in part.faces
                )
            ):
                return True
        return False

    p = lambda pred, **args: nominal(part, pred, axis=stock(d), **args)
    return [
        body,
        lambda: p("cyl", d=32, kind="int", through=True, count=1),
        gland,
        lambda: p("holes", d=5, count=6, through=True, pcd=72, equal=True),
    ]
