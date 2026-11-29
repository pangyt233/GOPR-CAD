"""Mechanical requirement checks and fixed case parameters."""

import math

FACTS = {"S198": ("G01", "G02", "G03"), "S203": ("G01", "G02", "G03")}


def checks(case, part):
    import numpy as np
    from .plate_checks import slot_position
    from .prototype_checker import axial_body, axis_span, evaluator, nominal, stock

    e = evaluator()
    axis = e.axis_of(part, stock(96))
    ends = part.span(axis)

    def holes():
        return nominal(
            part,
            "holes",
            d=6,
            count=6,
            axis=stock(96),
            pcd=76,
            equal=True,
            through=True,
        )

    def centered_slot():
        caps = [
            g["axis"]
            for g in e.cyl_groups(part, 8, "int")
            if e.parallel(g["axis"].d, axis.d)
        ]
        if len(caps) != 2:
            return False
        u = caps[1].p - caps[0].p
        u -= u @ axis.d * axis.d
        length = np.linalg.norm(u)
        if not e.within(length, 20):
            return False
        u /= length
        axes = np.asarray((u, np.cross(axis.d, u), axis.d))
        x = slot_position(part, axis.point(ends[0]), axes, 28, 8, ends[1] - ends[0])
        return x is not None and e.within(x, 0)

    def chamfer():
        cones = e._coaxial_faces(part, axis, "cone")
        if len(cones) != 1:
            return False
        f = cones[0]
        lo, hi = axis_span(axis, f)
        apex = axis.t(f["apex"])
        radii = [abs(t - apex) * math.tan(math.radians(f["semi"])) for t in (lo, hi)]
        return (
            f["kind"] == "ext"
            and e.within(f["semi"], 45, 0.5)
            and e.within(hi - lo, 1)
            and e.within(max(radii), 48)
            and any((e.within(min(abs(lo - end), abs(hi - end)), 0) for end in ends))
        )

    return [
        lambda: axial_body(part, 96, 16),
        centered_slot if case == "S198" else chamfer,
        holes,
    ]
