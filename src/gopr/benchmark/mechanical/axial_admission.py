"""Mechanical requirement checks and fixed case parameters."""

import math
from . import angle_support_family
from . import bent_rod_family
from . import bush_family
from . import cap_family
from . import contact_prototypes
from . import contact_foot_family
from . import fit_range_family
from . import guide_bar_family
from . import housing_family
from . import pedestal_prototypes
from . import pedestal_family
from . import post_pair_family
from . import rectangular_plate_family
from . import round_plate_prototypes
from . import round_rod_prototypes
from . import shaft_family
from . import sleeve_prototypes
from . import spline_family
from . import thread_prototypes
from . import thread_family
from . import tray_family

FACTS = {
    "S049": ("G01", "G02", "G04"),
    "S050": ("G01", "G02", "G04"),
    "S051": ("G01", "G02", "G03"),
    "S052": ("G01", "G02"),
    "S053": ("G01", "G02", "G04"),
    "S054": ("G01", "G02"),
    "S055": ("G01", "G02"),
    "S059": ("G01", "G02"),
    "S060": ("G01", "G02"),
    "S065": ("G01", "G04", "G02"),
}
BASE = {
    "S049": (46, 76),
    "S050": (46, 76),
    "S051": (46, 76),
    "S052": (54, 56),
    "S053": (46, 76),
    "S054": (32, 56),
    "S055": (52, 54),
    "S059": (52, 54),
    "S060": (54, 56),
    "S065": (54, 56),
}
STEPPED = {"S052", "S060", "S065"}
TAPERED = {"S055", "S059"}
OTHER_CASES = {
    case: module
    for module in (
        sleeve_prototypes,
        round_plate_prototypes,
        thread_prototypes,
        pedestal_prototypes,
        round_rod_prototypes,
        contact_prototypes,
        rectangular_plate_family,
        tray_family,
        pedestal_family,
        housing_family,
        angle_support_family,
        bush_family,
        shaft_family,
        contact_foot_family,
        post_pair_family,
        thread_family,
        cap_family,
        fit_range_family,
        spline_family,
        guide_bar_family,
        bent_rod_family,
    )
    for case in module.FACTS
}
CASE_FACTS = FACTS | {case: module.FACTS[case] for case, module in OTHER_CASES.items()}


def checks(case, part):
    from .axial_checks import blind_bore, cone_dims, flats, joined_cylinders
    from .prototype_checker import (
        axial_body,
        axis_span,
        cylindrical_faces,
        evaluator,
        nominal,
        stock,
    )

    e = evaluator()
    d, h = BASE[case]
    if case == "S054":
        d = max(
            (
                2 * f["r"]
                for f in part.faces
                if f["type"] == "cyl" and f["kind"] == "ext"
            ),
            default=0,
        )
    axis = e.axis_of(part, stock(d))
    ends = part.span(axis)

    def rim(rounded, size, allowed):
        faces = e._coaxial_faces(part, axis, "torus" if rounded else "cone")
        found = []
        for face in faces:
            lo, hi = axis_span(axis, face)
            end = next(
                (
                    i
                    for i, value in enumerate(ends)
                    if e.within(min(abs(lo - value), abs(hi - value)), 0)
                ),
                None,
            )
            if end is None:
                continue
            if rounded:
                correct = e.within(face["minor"], size) and e.within(
                    face["major"] + face["minor"], d / 2
                )
            else:
                apex = axis.t(face["apex"])
                radii = [
                    abs(z - apex) * math.tan(math.radians(face["semi"]))
                    for z in (lo, hi)
                ]
                correct = (
                    e.within(face["semi"], 45, 0.5)
                    and e.within(hi - lo, size)
                    and e.within(max(radii), d / 2)
                )
            found.append((end, correct))
        return len(found) == 1 and found[0][0] in allowed and found[0][1]

    def blind_end(i):
        return blind_bore(part, d, 7, 12, ("min" if i == 0 else "max",))

    if case == "S049":
        return [
            lambda: axial_body(part, d, h),
            lambda: flats(part, d, 4, 16),
            lambda: rim(True, 1.5, (0, 1)),
        ]
    if case == "S050":
        bore_side = {i for i in range(2) if blind_end(i)}
        for face in e._coaxial_faces(part, axis, "cyl"):
            if face["kind"] == "int":
                lo, hi = axis_span(axis, face)
                bore_side.update(
                    (
                        i
                        for i, end in enumerate(ends)
                        if min(abs(lo - end), abs(hi - end)) <= 1
                    )
                )
        return [
            lambda: axial_body(part, d, h),
            lambda: any((blind_end(i) for i in range(2))),
            lambda: rim(False, 1, set(range(2)) - bore_side),
        ]
    if case == "S051":
        cones = e._coaxial_faces(part, axis, "cone")

        def cone_radii(face):
            lo, hi = axis_span(axis, face)
            apex = axis.t(face["apex"])
            slope = math.tan(math.radians(face["semi"]))
            return (lo, hi, abs(lo - apex) * slope, abs(hi - apex) * slope)

        bore_faces = cylindrical_faces(part, axis, "int", 6)
        countersinks = []
        bore_entries = set()
        for cone in cones:
            if cone["kind"] != "int":
                continue
            lo, hi, rlo, rhi = cone_radii(cone)
            for end, sign, entry, floor, outer, inner in (
                (ends[0], 1, lo, hi, rlo, rhi),
                (ends[1], -1, hi, lo, rhi, rlo),
            ):
                if e.within(entry, end):
                    bore_entries.add((end, sign))
                    if (
                        e.within(floor, end + 2 * sign)
                        and e.within(outer, 5)
                        and e.within(inner, 3)
                        and e.within(cone["semi"], 45, 0.5)
                    ):
                        countersinks.append((end, sign))

        def seated_bore():
            for end, sign in countersinks:
                a, b = sorted((end + 2 * sign, end + 12 * sign))
                limit = end + 12 * sign
                if (
                    len(bore_faces) == 1
                    and all(
                        (
                            e.within(x, y)
                            for x, y in zip(axis_span(axis, bore_faces[0]), (a, b))
                        )
                    )
                    and any(
                        (
                            f["type"] == "plane"
                            and e.parallel(f["normal"], axis.d)
                            and e.within(axis.t(f["point"]), limit)
                            and e.within(f["face"].Area(), 9 * math.pi, 0.12)
                            for f in part.faces
                        )
                    )
                ):
                    return True
            return False

        def vee_groove():
            for end, sign in bore_entries:
                center = end + 9 * sign
                intervals = [
                    (center - 4, center - 2, 23, 21),
                    (center + 2, center + 4, 21, 23),
                ]
                flanks = [
                    cone_radii(f)
                    for f in cones
                    if f["kind"] == "ext" and e.within(f["semi"], 45, 0.5)
                ]
                roots = cylindrical_faces(part, axis, "ext", 42)
                if (
                    all(
                        (
                            any(
                                (
                                    all((e.within(x, y) for x, y in zip(r, target)))
                                    for r in flanks
                                )
                            )
                            for target in intervals
                        )
                    )
                    and len(roots) == 1
                    and all(
                        (
                            e.within(x, y)
                            for x, y in zip(
                                axis_span(axis, roots[0]), (center - 2, center + 2)
                            )
                        )
                    )
                ):
                    return True
            return False

        return [lambda: axial_body(part, d, h), seated_bore, vee_groove]
    if case in STEPPED:
        neck = cylindrical_faces(part, axis, "ext", 30)
        base = cylindrical_faces(part, axis, "ext", d)
        tip = {
            i
            for f in neck
            for i, end in enumerate(ends)
            if min((abs(z - end) for z in axis_span(axis, f))) <= e.LIN
        }

        def arbor():
            return (
                joined_cylinders(part, d, 30, 24)
                and e.within(ends[1] - ends[0], 80)
                and (len(tip) == 1)
            )

        if case == "S052":
            return [
                arbor,
                lambda: len(tip) == 1 and rim(True, 1.5, set(range(2)) - tip),
            ]
        if case == "S065":
            return [
                arbor,
                lambda: len(tip) == 1 and rim(False, 1, set(range(2)) - tip),
                lambda: any((blind_end(i) for i in tip)),
            ]
        band = ends[0] + 28 if tip == {1} else ends[1] - 28

        def single_flat():
            faces = [
                f
                for f in part.faces
                if f["type"] == "plane" and abs(f["normal"] @ axis.d) < 0.001
            ]
            if len(faces) != 1 or len(tip) != 1:
                return False
            face = faces[0]
            lo, hi = axis_span(axis, face)
            return (
                e.within(hi - lo, 16)
                and e.within((lo + hi) / 2, band)
                and e.within(abs((face["point"] - axis.p) @ face["normal"]), d / 2 - 3)
            )

        return [arbor, single_flat]
    if case in TAPERED:
        base = cylindrical_faces(part, axis, "ext", d)
        lo = min((axis_span(axis, f)[0] for f in base))
        hi = max((axis_span(axis, f)[1] for f in base))
        free = 0 if abs(ends[0] - lo) < abs(ends[1] - hi) else 1
        shoulder = hi if free == 0 else lo
        inside = -1 if free == 0 else 1

        def spindle():
            return (
                e.within(ends[1] - ends[0], 76)
                and e.within(abs(shoulder - ends[free]), 54)
                and cone_dims(part, d, 36, 24, 22, connected=True)
            )

        if case == "S059":
            return [spindle, lambda: rim(True, 1.5, {free})]

        def curved_groove():
            check = [f for f in e._coaxial_faces(part, axis, "torus")]
            radius = 3.25
            return len(check) == 1 and any(
                (
                    e.within(f["minor"], radius)
                    and e.within(f["major"] - f["minor"], d / 2 - 2)
                    and e.within(axis.t(f["loc"]), shoulder + inside * 9)
                    for f in check
                )
            )

        return [spindle, curved_groove]
    if case == "S053":

        def located_groove():
            faces = cylindrical_faces(part, axis, "ext", 40)
            return len(faces) == 1 and any(
                (
                    e.within(hi - lo, 4)
                    and any((e.within(abs((lo + hi) / 2 - end), 9) for end in ends))
                    for lo, hi in (axis_span(axis, faces[0]),)
                )
            )

        return [
            lambda: axial_body(part, d, h),
            located_groove,
            lambda: nominal(
                part, "cyl", d=10, kind="int", axis=stock(d), count=1, through=True
            ),
        ]
    return [
        lambda: 30 - e.LIN <= d <= 34 + e.LIN
        and 52 - e.LIN <= ends[1] - ends[0] <= 60 + e.LIN,
        lambda: rim(False, 1, (0, 1)),
    ]
