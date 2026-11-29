"""Mechanical requirement checks and fixed case parameters."""

import math

FACTS = {"S396": ("G01", "G02")}


def checks(case, part):
    from .prototype_checker import (
        axial_body,
        cylindrical_faces,
        evaluator,
        physical_thread,
        stock,
    )

    e = evaluator()
    axis = e.axis_of(part, stock(30))
    start, end = part.span(axis)
    minor = 30 - 5 * math.sqrt(3) / 4
    spans = [
        e._cyl_interval(axis, f) for f in cylindrical_faces(part, axis, "ext", minor)
    ]
    end_a = min((a for a, b in spans), default=float("inf"))
    end_b = max((b for a, b in spans), default=-float("inf"))

    def relief():
        measured = [
            e._cyl_interval(axis, f) for f in cylindrical_faces(part, axis, "ext", 24)
        ]
        if len(measured) != 1 or not spans:
            return False
        a, b = measured[0]
        if not e.within(b - a, 4):
            return False
        if e.within(end_a, start):
            return e.within(a, end_b)
        if e.within(end_b, end):
            return e.within(b, end_a)
        return False

    return [
        lambda: axial_body(part, 30, 80) and physical_thread(part, 30, 2, 22),
        relief,
    ]
