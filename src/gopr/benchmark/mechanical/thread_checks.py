"""Mechanical requirement checks and fixed case parameters."""

import math
import numpy as np
from .prototype_checker import (
    axial_body,
    axis_span,
    cylindrical_faces,
    evaluator,
    nominal,
    physical_thread,
    stock,
)
from .thread_designs import HEADS, RELIEFS, THREADS


def checks_for(task, part):
    e = evaluator()
    d, h, p, ll = THREADS[task]
    axis = e.axis_of(part, stock(d))
    end_lo, end_hi = part.span(axis)
    same = lambda a, b: e.within(float(a), b)
    thread = lambda: physical_thread(part, d, p, ll)
    body = lambda: axial_body(part, d, h)
    head_spec = HEADS.get(task)
    flats0 = []
    if head_spec:
        kind, size, head_height = head_spec
        if kind == "hex":
            flats0 = [
                f
                for f in part.faces
                if f["type"] == "plane"
                and abs(axis.d @ f["normal"]) < 0.001
                and same((f["point"] - axis.p) @ f["normal"], size / 2)
            ]
            spans = [axis_span(axis, f) for f in flats0]
        else:
            spans = [
                e._cyl_interval(axis, f)
                for f in cylindrical_faces(part, axis, "ext", size)
            ]
        if spans:
            a, b = (min((q[0] for q in spans)), max((q[1] for q in spans)))
            direction = 1 if same(a, end_lo) else -1
        else:
            a, b, direction = (end_lo, end_hi, 1)
        outer, tip = (end_lo, end_hi) if direction == 1 else (end_hi, end_lo)
        observed_head = b - a + (0.6 if task == "T17" else 0)
        shoulder = outer + direction * head_height

        def head():
            if kind == "round":
                return bool(spans) and same(observed_head, head_height)
            if not spans or len(flats0) != 6:
                return False
            angles = sorted(
                (
                    math.atan2(f["normal"] @ axis.v, f["normal"] @ axis.u)
                    % (2 * math.pi)
                    for f in flats0
                )
            )
            if not all(
                (
                    same(math.degrees((v - u) % (2 * math.pi)), 60)
                    for u, v in zip(angles, angles[1:] + angles[:1])
                )
            ):
                return False
            if task == "T17":
                return any(
                    (
                        f["type"] == "plane"
                        and e.parallel(f["normal"], axis.d)
                        and same(axis.t(f["point"]), shoulder)
                        and (f["face"].Area() > 100)
                        for f in part.faces
                    )
                )
            return same(observed_head, head_height)

        def stem():
            return same(abs(tip - shoulder), h) and any(
                (
                    same(min((lo, hi), key=lambda t: abs(t - shoulder)), shoulder)
                    for f in cylindrical_faces(part, axis, "ext", d)
                    for lo, hi in (e._cyl_interval(axis, f),)
                )
            )

    else:
        direction = 1
        tip = end_hi
        roots = cylindrical_faces(part, axis, "ext", d - 5 * math.sqrt(3) * p / 8)
        spans = [e._cyl_interval(axis, f) for f in roots]
        if any((same(lo, end_lo) for lo, hi in spans)):
            tip, direction = (end_lo, -1)

    def relief():
        width, root = RELIEFS[task]
        target = tip - direction * (ll + width / 2)
        return any(
            (
                same(hi - lo, width) and same((lo + hi) / 2, target)
                for f in cylindrical_faces(part, axis, "ext", root)
                for lo, hi in (e._cyl_interval(axis, f),)
            )
        )

    if task == "R21":

        def opposed():
            return (
                len(
                    [
                        f
                        for f in part.faces
                        if f["type"] == "plane"
                        and abs(f["normal"] @ axis.d) < 0.001
                        and same((f["point"] - axis.p) @ f["normal"], 14)
                        and same(np.ptp(axis_span(axis, f)), 14)
                        and same(sum(axis_span(axis, f)) / 2, outer + direction * 18)
                    ]
                )
                == 2
            )

        return [head, stem, thread, relief, opposed]
    if task == "R23":
        bore = lambda: nominal(
            part, "cyl", d=12, kind="int", axis=stock(d), through=True, count=1
        )
        return [head, stem, thread, bore]
    if task == "T14":

        def plain():
            end = end_hi if direction < 0 else end_lo
            a, b = sorted((end + direction * 0.05, end + direction * 26.95))
            return all(
                (
                    any(
                        (
                            same(x, a) and same(y, b)
                            for x, y in part.runs_line(
                                axis.point(0, d / 2 - 0.04, i * math.pi / 2),
                                axis.d,
                                a,
                                b,
                            )
                        )
                    )
                    for i in range(4)
                )
            )

        return [body, thread, plain]
    if task == "T17":

        def chamfer():
            chamfers = []
            for f in part.faces:
                if f["type"] != "plane" or not same(
                    abs(f["normal"] @ axis.d), math.sqrt(0.5)
                ):
                    continue
                lo, hi = axis_span(axis, f)
                if same(np.ptp((lo, hi)), 0.6) and same(
                    max((lo, hi), key=lambda t: (t - outer) * direction), shoulder
                ):
                    chamfers.append(f)
            return len(chamfers) == 6

        return [head, stem, thread, chamfer]
    if task == "T23":

        def socket():
            walls = [
                f
                for f in part.faces
                if f["type"] == "plane"
                and abs(f["normal"] @ axis.d) < 0.001
                and same((f["point"] - axis.p) @ f["normal"], -7)
                and same(f["face"].Area(), 112)
            ]
            return (
                len(walls) == 4
                and any(
                    (
                        e.parallel(f["normal"], g["normal"])
                        for f in walls
                        for g in flats0
                    )
                )
                and any(
                    (
                        f["type"] == "plane"
                        and same(f["face"].Area(), 196)
                        and same(axis.t(f["point"]), outer + direction * 8)
                        for f in part.faces
                    )
                )
            )

        return [head, socket, stem, thread]
    if task == "T33":
        return [body, thread, relief]
    raise KeyError(task)
