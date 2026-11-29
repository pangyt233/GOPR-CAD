"""Mechanical requirement checks and fixed case parameters."""

import math

FACTS = {"S348": ("G01", "G02", "G03"), "S354": ("G01", "G02", "G03")}


def checks(case, part):
    from .axial_checks import blind_bore, radial_groups
    from .prototype_checker import axial_body, axis_span, evaluator, stock

    e = evaluator()
    axis = e.axis_of(part, stock(36))
    ends = part.span(axis)

    def rim_end():
        cones = e._coaxial_faces(part, axis, "cone")
        if len(cones) != 1:
            return set()
        f = cones[0]
        a, b = axis_span(axis, f)
        apex = axis.t(f["apex"])
        major = max((abs(t - apex) for t in (a, b))) * math.tan(math.radians(f["semi"]))
        if (
            f["kind"] != "ext"
            or not e.within(b - a, 0.8)
            or (not e.within(f["semi"], 45, 0.5))
            or (not e.within(major, 18))
        ):
            return set()
        return {end for end in ends if e.within(a, end) or e.within(b, end)}

    def flat_band():
        face_pairs = e._plane_pairs(part, 30, "material")
        for datum in rim_end():
            for left, right, *_ in face_pairs:
                spans = [axis_span(axis, f) for f in (left, right)]
                if all(
                    (
                        abs(f["normal"] @ axis.d) < 0.001
                        and e.within(abs((f["point"] - axis.p) @ f["normal"]), 15)
                        for f in (left, right)
                    )
                ) and all(
                    (
                        e.within(b - a, 20) and e.within(abs((b + a) / 2 - datum), 45)
                        for a, b in spans
                    )
                ):
                    return True
        return False

    def bore_ends():
        return {
            end
            for i, end in enumerate(ends)
            if blind_bore(part, 36, 8, 16, (("min", "max")[i],))
        }

    def cross():
        holes = [radial_groups(part, axis, d) for d in (5, 6)]
        if any((len(g) != 1 for g in holes)):
            return False
        first, second = (g[0]["axis"] for g in holes)
        if abs(first.d @ second.d) >= 0.001:
            return False
        stations = [axis.t(g.p) for g in (first, second)]
        if not any(
            (
                all(
                    (
                        e.within(abs(t - end), wants)
                        for t, wants in zip(stations, (30, 62))
                    )
                )
                for end in bore_ends()
            )
        ):
            return False
        return all(
            (
                not part.runs_line(axis.point(t), g.d, -18.1, 18.1)
                for t, g in zip(stations, (first, second))
            )
        )

    features = (
        (lambda: len(rim_end()) == 1, flat_band)
        if case == "S348"
        else (lambda: bool(bore_ends()), cross)
    )
    return [lambda: axial_body(part, 36, 112), *features]
