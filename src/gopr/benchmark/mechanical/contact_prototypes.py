"""Mechanical requirement checks and fixed case parameters."""

import math

FACTS = {"S447": ("G01", "G02"), "S454": ("G01", "G02")}


def checks(case, part):
    from .prototype_checker import axis_span, cylindrical_faces, evaluator, stock

    e = evaluator()
    axis = e.axis_of(part, stock(46))
    end_min, end_max = part.span(axis)
    surfaces = cylindrical_faces(part, axis, "ext", 46)
    segments = [axis_span(axis, f) for f in surfaces]
    caps = [f for f in part.faces if f["type"] == "sphere" and f["kind"] == "ext"]
    if len(caps) != 1 or not segments:
        return [lambda: False, lambda: False]
    cap = caps[0]
    center = axis.t(cap["centre"])
    sign = 1 if e.within(center + cap["r"], end_max) else -1
    foot_end, summit = (end_min, end_max) if sign == 1 else (end_max, end_min)
    contact = max(
        (t for interval in segments for t in interval), key=lambda t: t * sign
    )

    def body():
        return (
            e.within(cap["r"], 18)
            and e.within(center + sign * cap["r"], summit)
            and (e.line_dist(cap["centre"], axis.d, axis.p) <= e.LIN)
            and e.within(abs(summit - foot_end), 17)
            and e.within(abs(summit - contact), 7)
        )

    def rim():
        rounds = e._coaxial_faces(part, axis, "torus")
        return len(rounds) == 1 and any(
            (
                e.within(f["minor"], 1.5)
                and e.within(f["major"] + f["minor"], 23)
                and any((e.within(foot_end, t) for t in axis_span(axis, f)))
                for f in rounds
            )
        )

    def counterbored():
        for diameter, outside, inside in ((12, 0, 2), (6, 2, 6)):
            wanted = sorted((foot_end + outside * sign, foot_end + inside * sign))
            walls = cylindrical_faces(part, axis, "int", diameter)
            if len(walls) != 1 or not all(
                (e.within(t, u) for t, u in zip(axis_span(axis, walls[0]), wanted))
            ):
                return False
        return any(
            (
                f["type"] == "plane"
                and e.parallel(axis.d, f["normal"])
                and e.within(axis.t(f["point"]), foot_end + 6 * sign)
                and e.within(f["face"].Area(), 9 * math.pi, 0.12)
                for f in part.faces
            )
        )

    return [body, rim if case == "S447" else counterbored]
