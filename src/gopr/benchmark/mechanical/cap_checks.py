"""Mechanical requirement checks and fixed case parameters."""

import math
import numpy as np
from .cap_designs import CAPS, STOCK
from .plate_checks import frame
from .prototype_checker import evaluator


def checks_for(task, part):
    e = evaluator()
    same = lambda a, b: e.within(float(a), b)
    spheres = [f for f in part.faces if f["type"] == "sphere" and f["kind"] == "ext"]
    r, rise = CAPS[task]
    if task == "T21":
        origin, axes, dims = frame(part)
        floor = next(
            (
                f
                for f in part.faces
                if f["type"] == "plane"
                and f["normal"] @ axes[2] < -0.999
                and same((f["point"] - origin) @ axes[2], 0)
            ),
            None,
        )
        if floor:
            from .prototype_checker import face_bounds

            a, b = face_bounds(floor, origin, axes)
            dims = b - a
        cap = spheres[0] if len(spheres) == 1 else None

        def footprint():
            if not cap:
                return None
            point = (cap["centre"] - origin) @ axes.T
            h = point[2] + cap["r"] - 6
            if not 0 < h < 2 * cap["r"]:
                return None
            return (point[:2], h, math.sqrt(h * (2 * cap["r"] - h)))

        sample = footprint()

        def geometry():
            return (
                sample is not None
                and same(cap["r"], 16)
                and same(sample[1], 6)
                and all((same(v, 0) for v in sample[0]))
            )

        def containment():
            return (
                floor is not None
                and sample is not None
                and all(
                    (
                        abs(v) + sample[2] <= bound / 2 + e.LIN
                        for v, bound in zip(sample[0], dims[:2])
                    )
                )
            )

        return [
            lambda: all((same(v, t) for v, t in zip(dims[:2], (38, 30))))
            and any(
                (
                    f["type"] == "plane"
                    and f["normal"] @ axes[2] > 0.999
                    and same((f["point"] - origin) @ axes[2], 6)
                    for f in part.faces
                )
            ),
            geometry,
            containment,
        ]
    if task == "S39":
        disks = [
            f
            for f in part.faces
            if f["type"] == "plane"
            and len(f["face"].Wires()) == 1
            and all((edge.geomType() == "CIRCLE" for edge in f["face"].Edges()))
        ]
        radius = lambda: len(spheres) == 1 and same(spheres[0]["r"], r)
        base = lambda: len(disks) == 1 and same(
            disks[0]["face"].Area(), math.pi * 16**2
        )

        def smaller_cap():
            if len(disks) != 1 or len(spheres) != 1:
                return False
            disk, cap = (disks[0], spheres[0])
            return same(
                cap["r"] - (cap["centre"] - disk["point"]) @ disk["normal"], rise
            )

        return [radius, base, smaller_cap]
    dia, length = STOCK[task]
    shoulders = [f for f in part.faces if f["type"] == "cyl" and f["kind"] == "ext"]
    if not shoulders:
        return [lambda: False] * (2 if task in ("S34", "T36") else 3)
    shoulder = max(shoulders, key=lambda f: f["face"].Area())
    measured_d = shoulder["r"] * 2
    axis = e.Axis(shoulder["loc"], shoulder["dir"])
    spheres = [f for f in spheres if e.line_dist(f["centre"], axis.d, axis.p) <= e.LIN]
    segments = [
        e._cyl_interval(axis, f)
        for f in e._coaxial_faces(part, axis, "cyl")
        if f["kind"] == "ext" and same(f["r"] * 2, measured_d)
    ]
    low = min((a for a, _ in segments))
    high = max((b for _, b in segments))
    stock_ok = lambda: same(high - low, length) and same(measured_d, dia)
    if task == "S37":
        origin, axes, dimensions = frame(part)
        base = (
            lambda: same(dimensions[0], 44)
            and same(dimensions[1], 36)
            and any(
                (
                    p["type"] == "plane"
                    and p["normal"] @ axes[2] > 0.999
                    and same((p["point"] - origin) @ axes[2], 6)
                    for p in part.faces
                )
            )
        )
        stock_ok = (
            lambda: same(high - low, 18)
            and same(measured_d, dia)
            and all((same(q, 0) for q in ((axis.p - origin) @ axes.T)[:2]))
        )
    cone_ok = None
    faces = []
    if task == "R19":
        for f in e._coaxial_faces(part, axis, "cone"):
            if f["kind"] != "ext":
                continue
            points = np.array([v.toTuple() for v in f["face"].Vertices()])
            span = sorted((axis.t(point) for point in points))
            radii = sorted((e.line_dist(point, axis.d, axis.p) for point in points))
            if (
                same(span[-1] - span[0], 10)
                and same(radii[0], 11)
                and same(radii[-1], 14)
                and any((same(x, y) for x in (low, high) for y in (span[0], span[-1])))
            ):
                faces.append((span[0], span[-1]))
        cone_ok = lambda: len(faces) == 1

    def attachment():
        if len(spheres) != 1:
            return None
        cap = spheres[0]
        centre, radius = (axis.t(cap["centre"]), cap["r"])
        low_bound, high_bound = part.span(axis)
        candidates = faces[0] if len(faces) == 1 else (low, high)
        for sign, bound in ((-1, low_bound), (1, high_bound)):
            peak = centre + sign * radius
            if not same(bound, peak):
                continue
            contact = max(candidates, key=lambda v: v * sign)
            height = (peak - contact) * sign
            if e.LIN < height <= 2 * radius + e.LIN:
                return (radius, height, sign)
        return None

    cap = attachment()

    def capped():
        if cap is None:
            return False
        radius, height, sign = cap
        if task == "R20":
            return (
                same(radius, [16, 20])
                and same(height, [5, 7])
                and (math.sqrt(max(0.0, height * (2 * radius - height))) <= 17 + e.LIN)
            )
        if task == "S37":
            if sign * (axis.d @ axes[2]) < 0.999:
                return False
        return same(radius, r) and same(height, rise)

    if task == "S37":
        return [base, stock_ok, capped]
    if task == "D15":

        def opposite_groove():
            if cap is None:
                return False
            end = low if cap[2] > 0 else high
            return any(
                (
                    same(b - a, 3) and same(abs((a + b) / 2 - end), 8)
                    for f in e._coaxial_faces(part, axis, "cyl")
                    if f["kind"] == "ext" and same(f["r"], 13)
                    for a, b in (e._cyl_interval(axis, f),)
                )
            )

        return [stock_ok, capped, opposite_groove]
    if task == "R19":
        return [stock_ok, cone_ok, capped]
    if task == "R20":
        return [
            stock_ok,
            capped,
            lambda: not any(
                (f["type"] == "cyl" and f["kind"] == "int" for f in part.faces)
            ),
        ]
    return [stock_ok, capped]
