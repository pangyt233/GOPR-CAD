"""Mechanical requirement checks and fixed case parameters."""

import math
import numpy as np
from .drive_designs import INTERNAL, SPLINES
from .prototype_checker import (
    axis_span,
    axial_body,
    cylindrical_faces,
    evaluator,
    nominal,
    physical_thread,
    stock,
)


def checks_for(task, part):
    e = evaluator()
    same = lambda a, b: e.within(float(a), b)
    if task in SPLINES:
        diameter, height, root, count, width, span, relief = SPLINES[task]
        axis = e.axis_of(part, stock(diameter))
        ends = part.span(axis)
        tips = [
            axis_span(axis, f)
            for f in part.faces
            if f["type"] == "plane" and abs(f["normal"] @ axis.d) < 0.001
        ]
        sides = [
            (end, sign, [pair for pair in tips if any((same(t, end) for t in pair))])
            for end, sign in zip(ends, (1, -1))
        ]
        terminal = (
            max(sides, key=lambda tup: len(tup[2]))
            if any((vals for _, _, vals in sides))
            else None
        )
        body = lambda: axial_body(part, diameter, height)

        def span_ok():
            return terminal is not None and all(
                (
                    same(b - a, [16, 20] if task == "R24" else span)
                    for a, b in terminal[2]
                )
            )

        def angles_at(z, r):
            return sorted(
                (
                    (a + (b - a) % (2 * math.pi) / 2) % (2 * math.pi)
                    for a, b in part.runs_circle(axis, z, r)
                )
            )

        def spline_ok():
            if terminal is None:
                return False
            end, sign, faces = terminal
            z = end + sign * (faces[0][1] - faces[0][0]) / 2
            radial = (root + diameter) / 4
            if len(e._plane_pairs(part, width, "material")) < count:
                return False
            tooth_intervals = part.runs_circle(axis, z, radial)
            if len(tooth_intervals) != count:
                return False
            angles = []
            for a, b in tooth_intervals:
                arc = (b - a) % (2 * math.pi)
                if not same(2 * radial * math.sin(arc / 2), width):
                    return False
                angles.append((a + arc / 2) % (2 * math.pi))
            angles.sort()
            equal = all(
                (
                    same(math.degrees((b - a) % (2 * math.pi)), 360 / count)
                    for a, b in zip(angles, angles[1:] + angles[:1])
                )
            )
            gaps = [
                (a + (b - a) % (2 * math.pi) / 2) % (2 * math.pi)
                for a, b in zip(angles, angles[1:] + angles[:1])
            ]
            return (
                equal
                and all(
                    (
                        part.inside(axis.point(z, diameter / 2 - 2 * e.LIN, a))
                        for a in angles
                    )
                )
                and all(
                    (
                        part.inside(axis.point(z, root / 2 - 2 * e.LIN, a))
                        and (not part.inside(axis.point(z, root / 2 + 2 * e.LIN, a)))
                        for a in gaps
                    )
                )
            )

        def relief_ok():
            if terminal is None:
                return False
            end, sign, intervals = terminal
            spline_span = intervals[0][1] - intervals[0][0]
            for z in (spline_span + 0.15, spline_span + relief - 0.15):
                if not all(
                    (
                        part.inside(
                            axis.point(
                                end + sign * z, root / 2 - 2 * e.LIN, i * math.pi / 2
                            )
                        )
                        and (
                            not part.inside(
                                axis.point(
                                    end + sign * z,
                                    root / 2 + 2 * e.LIN,
                                    i * math.pi / 2,
                                )
                            )
                        )
                        for i in range(4)
                    )
                ):
                    return False
            return all(
                (
                    part.inside(
                        axis.point(
                            end + sign * (spline_span + relief + 0.15),
                            root / 2 + 2 * e.LIN,
                            i * math.pi / 2,
                        )
                    )
                    for i in range(4)
                )
            )

        combined = lambda: spline_ok() and span_ok()
        if task == "R24":

            def chamfer():
                if terminal is None:
                    return False
                far = ends[1] if terminal[1] > 0 else ends[0]
                cones = [
                    f
                    for f in e._coaxial_faces(part, axis, "cone")
                    if f["kind"] == "ext"
                ]
                return (
                    len(cones) == 1
                    and same(cones[0]["semi"], 45)
                    and any((same(far, lim) for lim in axis_span(axis, cones[0])))
                    and same(np.ptp(axis_span(axis, cones[0])), 1)
                )

            return [body, combined, chamfer]
        if task == "D06":
            return [body, combined]
        if task == "T27":

            def flat_pair():
                if terminal is None:
                    return []
                far = ends[1] if terminal[1] > 0 else ends[0]
                return [
                    f
                    for f in part.faces
                    if f["type"] == "plane"
                    and abs(f["normal"] @ axis.d) < 0.001
                    and same((f["point"] - axis.p) @ f["normal"], diameter / 2 - 2)
                    and any((same(station, far) for station in axis_span(axis, f)))
                ]

            def flats():
                fs = flat_pair()
                return (
                    len(fs) == 2
                    and fs[0]["normal"] @ fs[1]["normal"] < -0.999
                    and all((same(np.ptp(axis_span(axis, f)), 16) for f in fs))
                )

            def aligned():
                if terminal is None or len(flat_pair()) != 2:
                    return False
                z = terminal[0] + terminal[1] * span / 2
                angles = angles_at(z, (diameter + root) / 4)
                return len(angles) == count and all(
                    (
                        any(
                            (
                                np.dot(
                                    f["normal"],
                                    axis.u * math.cos(az) + axis.v * math.sin(az),
                                )
                                > 0.999
                                for az in angles
                            )
                        )
                        for f in flat_pair()
                    )
                )

            return [body, combined, flats, aligned]
        return (
            [body, spline_ok, span_ok] if task == "S42" else [body, combined, relief_ok]
        )
    if task in INTERNAL:
        d, h, bore, root, n, w, span = INTERNAL[task]
        axis = e.axis_of(part, stock(d))
        ends = part.span(axis)
        spans = [
            e._cyl_interval(axis, f) for f in cylindrical_faces(part, axis, "int", root)
        ]
        pole = next(
            (
                (end, sign)
                for end, sign in zip(ends, (1, -1))
                if spans
                and all(
                    (
                        any((same(end, val) for val in (lo, hi)))
                        and same(hi - lo, span)
                        for lo, hi in spans
                    )
                )
            ),
            None,
        )

        def internal_spline():
            if pole is None:
                return False
            z = pole[0] + pole[1] * span / 2
            r = (bore + root) / 4
            solids = sorted(part.runs_circle(axis, z, r))
            if len(solids) != n or len(e._plane_pairs(part, w, "void")) < n:
                return False
            centers = []
            for (_, hi), (lo, _) in zip(solids, solids[1:] + solids[:1]):
                opening = (lo - hi) % (2 * math.pi)
                if not same(2 * r * math.sin(opening / 2), w):
                    return False
                az = (hi + opening / 2) % (2 * math.pi)
                if part.inside(
                    axis.point(z, root / 2 - 2 * e.LIN, az)
                ) or not part.inside(axis.point(z, root / 2 + 2 * e.LIN, az)):
                    return False
                centers.append(az)
            centers.sort()
            return all(
                (
                    same(math.degrees((b - a) % (2 * math.pi)), 360 / n)
                    for a, b in zip(centers, centers[1:] + centers[:1])
                )
            )

        facts = [
            lambda: axial_body(part, d, h),
            lambda: nominal(
                part, "cyl", d=bore, kind="int", axis=stock(d), count=1, through=True
            ),
            internal_spline,
        ]
        if task == "R22":

            def radiused():
                if pole is None:
                    return False
                station = pole[0] + pole[1] * (h - 6)
                return any(
                    (
                        same(a, station - 2)
                        and same(b, station + 2)
                        and same(f["major"] - f["minor"], 25)
                        for f in e._coaxial_faces(part, axis, "torus")
                        for a, b in (axis_span(axis, f),)
                    )
                )

            facts.append(radiused)
        return facts
    diameter = 20 if task == "S43" else 16
    axis = e.axis_of(part, stock(diameter))
    ends = part.span(axis)
    if task == "S43":

        def relief():
            for f in cylindrical_faces(part, axis, "ext", 16):
                a, b = e._cyl_interval(axis, f)
                if same(b - a, 3) and any(
                    (same(abs((a + b) / 2 - t), 15.5) for t in ends)
                ):
                    return True
            return False

        return [
            lambda: axial_body(part, 20, 46),
            lambda: physical_thread(part, 20, 2, 14),
            relief,
        ]

    def shoulder_details():
        stock_faces = cylindrical_faces(part, axis, "ext", 24)
        if not stock_faces:
            return None
        a, b = e._cyl_interval(axis, stock_faces[0])
        shoulder_end, extended_end = min(
            ((a, ends[0], b, ends[1]), (b, ends[1], a, ends[0])),
            key=lambda s: abs(s[0] - s[1]),
        )[2:]
        return (a, b, shoulder_end, extended_end)

    details = shoulder_details()
    body = lambda: details is not None and same(details[1] - details[0], 28)
    extension = lambda: details is not None and same(abs(details[3] - details[2]), 24)

    def thread():
        if not extension() or not physical_thread(part, 16, 2, 18):
            return False
        end, tip = details[2:]
        sign = 1 if tip > end else -1
        return all(
            (
                part.inside(axis.point(end + 5.9 * sign, 7.96, k * math.pi / 2))
                for k in range(4)
            )
        )

    return [body, extension, thread]
