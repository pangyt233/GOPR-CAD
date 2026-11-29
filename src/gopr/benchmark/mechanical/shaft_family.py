"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
import math
from .shaft_family_specs import ROWS


@dataclass(frozen=True)
class Blank:
    diameter: float
    barrel: float
    section: str = "cylinder"
    tip_diameter: float = 0
    tip_length: float = 0
    nose_end: float = 0
    journal_a: float = 0

    @property
    def lower(self):
        return 18 if self.journal_a else 0

    @property
    def upper(self):
        return self.lower + self.barrel

    @property
    def height(self):
        return self.upper + self.tip_length


STOCK = {
    "journal": Blank(46, 76),
    "taper_nose": Blank(52, 54, "cone", 36, 22, 24),
    "shoulder": Blank(54, 56, "cylinder", 30, 24),
    "double_journal": Blank(56, 48, "cylinder", 26, 20, journal_a=32),
    "shaft_range": Blank(32, 56),
    "hex_drive": Blank(50, 58, "prism", 26, 22),
}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    "body": ({"length_delta": 4}, {"diameter_delta": 2}),
    "range_body": ({"length_delta": 6}, {"diameter_delta": 4}),
    "groove_v": (
        {"width": 9},
        {"depth": 2.8},
        {"offset": 12},
        {"angle": 75},
        {"swap": True},
    ),
    "groove_rect": ({"width": 5}, {"depth": 4}, {"offset": 12}, {"swap": True}),
    "groove_round": ({"width": 7}, {"depth": 3}, {"offset": 12}, {"swap": True}),
    "outer_chamfer": ({"size": 1.5}, {"swap": True}, {"both": True}),
    "outer_round": ({"size": 2.1}, {"swap": True}, {"both": True}),
    "through": ({"d": 11}, {"offset": 2}, {"blind": True}),
    "radial": (
        {"d": 11},
        {"radial_d": 5},
        {"radial_offset": 3},
        {"pierce": True},
        {"miss": True},
    ),
    "flat": ({"width": 18}, {"depth": 2}, {"offset": 3}),
    "flat_pair": ({"width": 18}, {"depth": 3}, {"offset": 3}, {"single": True}),
    "flat_bore": (
        {"width": 16},
        {"depth": 3},
        {"cross": 6},
        {"offset": 3},
        {"angle": 25},
        {"single": True},
    ),
    "diametral": ({"cross": 7}, {"offset": 3}, {"blind": True}, {"offcenter": 2}),
    "drill": ({"d": 7}, {"depth": 12}, {"tip": 100}, {"swap": True}, {"offset": 2}),
    "sink_a": (
        {"d": 7},
        {"depth": 14},
        {"head": 11},
        {"angle": 110},
        {"offset": 2},
        {"swap": True},
    ),
    "blind_a": ({"d": 9}, {"depth": 14}, {"offset": 2}, {"swap": True}),
    "blind_b": ({"d": 8}, {"depth": 16}, {"offset": 2}, {"swap": True}),
    "counter_b": (
        {"d": 7},
        {"depth": 13},
        {"head": 11},
        {"head_depth": 4},
        {"offset": 2},
        {"swap": True},
    ),
    "range_blind": (
        {"d": 11},
        {"depth": 14},
        {"remaining": 17},
        {"offset": 2},
        {"swap": True},
    ),
    "range_flats": ({"width": 14}, {"af": 24}, {"offset": 3}, {"single": True}),
    "range_groove": (
        {"width": 5},
        {"offset": 10},
        {"depth": 0.5},
        {"root": 25},
        {"swap": True},
    ),
}


def bind(case):
    stock, details = ROWS[case]
    blank = STOCK[stock]
    FACTS[case] = ("G01", *details)
    roles = {"G01": "range_body" if stock == "shaft_range" else "body", **details}
    CONTROLS[case] = tuple(
        (
            (fact, {"override": (fact, p)})
            for fact, role in roles.items()
            for p in NEGATIVES[role]
            if not p.get("swap") or blank.tip_length
        )
    )
    if stock == "shaft_range":
        ALTERNATIVES[case] = {"alternate": True}


for _case in ROWS:
    bind(_case)


def add_case(case, stock, details):
    if (
        case in ROWS
        or stock not in STOCK
        or (not details)
        or any(
            (
                feature not in NEGATIVES or feature in ("body", "range_body")
                for feature in details.values()
            )
        )
    ):
        raise ValueError("Invalid isolated shaft recipe")
    ROWS[case] = (stock, dict(sorted(details.items())))
    bind(case)


def hole_spec(blank, role):
    if role == "blind_b":
        remaining = (
            8 if blank.journal_a else 10 if blank.section in ("cone", "prism") else 12
        )
        depth = blank.tip_length - remaining if blank.tip_length else 12
        return (7, depth, 1)
    return {
        "drill": (6, 10, 0),
        "sink_a": (6, 12, 0),
        "blind_a": (8, 12, 0),
        "range_blind": (10, 18, 0),
        "counter_b": (6, 11, 1),
    }[role]


def flat_spec(role):
    return {
        "flat": (16, 3, 1),
        "flat_pair": (16, 4, 2),
        "flat_bore": (18, 4, 2),
        "range_flats": (16, 2.5, 2),
    }[role]


def checks(case, part):
    import numpy as np
    from .prototype_checker import axis_span, cylindrical_faces, evaluator, stock

    e = evaluator()
    family, roles = ROWS[case]
    b = STOCK[family]
    ranged = family == "shaft_range"
    axis = e.axis_of(part, stock([30, 34] if ranged else b.diameter))
    ends = part.span(axis)
    height = ends[1] - ends[0]
    planes = [f for f in part.faces if f["type"] == "plane"]

    def eq(a, v):
        return e.within(float(a), float(v))

    def match(a, v):
        return all((eq(x, y) for x, y in zip(a, v, strict=True)))

    def evaluate(sign):
        end = ends[0 if sign == 1 else 1]
        origin = axis.point(end)
        z = sign * axis.d
        length = height if ranged else b.barrel
        center = b.lower + length / 2

        def station(point):
            return sign * (axis.t(point) - end)

        def band(face):
            return tuple(sorted((sign * (s - end) for s in axis_span(axis, face))))

        def cyls(d, kind):
            return cylindrical_faces(part, axis, kind, d)

        def cyl_band(d, kind, lo, hi):
            return any((match(band(f), (lo, hi)) for f in cyls(d, kind)))

        def radii(f):
            apex = station(f["apex"])
            return tuple(
                (abs(pos - apex) * math.tan(math.radians(f["semi"])) for pos in band(f))
            )

        nominal_faces = [
            f
            for f in e._coaxial_faces(part, axis, "cyl")
            if f["kind"] == "ext"
            and (
                30 - e.LIN <= 2 * f["r"] <= 34 + e.LIN
                if ranged
                else eq(2 * f["r"], b.diameter)
            )
        ]
        diameter = max((2 * f["r"] for f in nominal_faces), default=b.diameter)

        def hex_faces():
            normals = []
            for plane in planes:
                if abs(plane["normal"] @ z) > 0.001:
                    continue
                if eq(
                    (plane["point"] - origin) @ plane["normal"], b.tip_diameter / 2
                ) and match(band(plane), (b.upper, b.height)):
                    normals.append(plane["normal"])
            theta = sorted(
                (math.atan2(n @ axis.v, n @ axis.u) % math.tau for n in normals)
            )
            return len(theta) == 6 and all(
                (
                    eq(math.degrees((v - u) % math.tau), 60)
                    for u, v in zip(theta, theta[1:] + theta[:1])
                )
            )

        def tip():
            if not b.tip_length:
                return True
            if b.section == "prism":
                return hex_faces()
            if b.section == "cone":
                return any(
                    (
                        f["kind"] == "ext"
                        and match(band(f), (b.upper, b.height))
                        and match(radii(f), (b.tip_diameter / 2, b.nose_end / 2))
                        for f in e._coaxial_faces(part, axis, "cone")
                    )
                )
            return cyl_band(b.tip_diameter, "ext", b.upper, b.height)

        def body():
            if not nominal_faces or not tip():
                return False
            if ranged and (not 52 - e.LIN <= height <= 60 + e.LIN):
                return False
            if not ranged and (not eq(height, b.height)):
                return False
            lo = min((band(f)[0] for f in nominal_faces))
            hi = max((band(f)[1] for f in nominal_faces))
            if b.journal_a:
                if not eq(lo, b.lower) or not any(
                    (
                        a <= 1.5 + e.LIN and eq(t, b.lower)
                        for f in cyls(b.journal_a, "ext")
                        for a, t in (band(f),)
                    )
                ):
                    return False
            elif lo > 1.5 + e.LIN:
                return False
            return eq(hi, b.upper) if b.tip_length else hi >= height - 1.5 - e.LIN

        def through():
            return cyl_band(10, "int", 0, height) and (
                not part.runs_line(axis.p, axis.d, ends[0] - 0.1, ends[1] + 0.1)
            )

        def transverse(d, radial=False, flat_normals=None):
            found = 0
            for g in e.cyl_groups(part, d, "int"):
                line = g["axis"]
                if abs(line.d @ z) > 0.001 or not eq(station(line.p), center):
                    continue
                point = origin + center * z
                if e.lines_dist(point, z, line.p, line.d) > e.LIN:
                    continue
                filled = part.runs_line(point, line.d, -diameter, diameter)
                if radial:
                    okay = len(filled) == 1 and any(
                        (
                            match(filled[0], span)
                            for span in ((-diameter / 2, -5), (5, diameter / 2))
                        )
                    )
                else:
                    okay = not filled
                if flat_normals is not None:
                    okay = okay and all((e.parallel(line.d, n) for n in flat_normals))
                found += bool(okay)
            return found == 1

        def flats(role):
            width, depth, count = flat_spec(role)
            offsets, normals = ([], [])
            for f in planes:
                n = f["normal"]
                if abs(n @ z) > 0.001 or not match(
                    band(f), (center - width / 2, center + width / 2)
                ):
                    continue
                d = (f["point"] - origin) @ n
                valid_depth = (
                    13 - e.LIN <= d <= 14 + e.LIN
                    if role == "range_flats"
                    else eq(d, diameter / 2 - depth)
                )
                if valid_depth:
                    offsets.append(d)
                    normals.append(n)
            if len(normals) != count:
                return False
            if count == 2 and (
                not eq(normals[0] @ normals[1], -1) or not eq(offsets[0], offsets[1])
            ):
                return False
            return role != "flat_bore" or transverse(5, flat_normals=normals)

        def groove(role):
            at = (
                b.lower + 9
                if role in ("groove_rect", "groove_v")
                else b.lower + length - (8 if role == "range_groove" else 9)
            )
            if role == "groove_rect":
                return cyl_band(diameter - 6, "ext", at - 2, at + 2)
            if role == "range_groove":
                return any(
                    (
                        f["kind"] == "ext"
                        and 26 - e.LIN <= 2 * f["r"] <= diameter - 2 + e.LIN
                        and match(band(f), (at - 2, at + 2))
                        for f in e._coaxial_faces(part, axis, "cyl")
                    )
                )
            if role == "groove_round":
                return any(
                    (
                        match(
                            (station(f["loc"]), f["minor"], f["major"]),
                            (at, 3.25, diameter / 2 + 1.25),
                        )
                        and match(band(f), (at - 3, at + 3))
                        for f in e._coaxial_faces(part, axis, "torus")
                    )
                )
            if not cyl_band(diameter - 4, "ext", at - 2, at + 2):
                return False
            cones = [
                f
                for f in e._coaxial_faces(part, axis, "cone")
                if f["kind"] == "ext" and eq(f["semi"], 45)
            ]
            r = diameter / 2
            return all(
                (
                    any(
                        (
                            match(band(f), limits) and match(radii(f), dims)
                            for f in cones
                        )
                    )
                    for limits, dims in (
                        ((at - 4, at - 2), (r, r - 2)),
                        ((at + 2, at + 4), (r - 2, r)),
                    )
                )
            )

        def rim(role):
            r = (b.journal_a or diameter) / 2
            rounded = role == "outer_round"
            if rounded:
                surfaces = e._coaxial_faces(part, axis, "torus")
                correct = any(
                    (
                        match((f["minor"], f["major"]), (1.5, r - 1.5))
                        and match(band(f), (0, 1.5))
                        for f in surfaces
                    )
                )
            else:
                surfaces = [
                    f
                    for f in e._coaxial_faces(part, axis, "cone")
                    if f["kind"] == "ext"
                ]
                correct = any(
                    (
                        eq(f["semi"], 45)
                        and match(band(f), (0, 1))
                        and match(radii(f), (r - 1, r))
                        for f in surfaces
                    )
                )
            extra = any(
                (eq(band(f)[1], height) and band(f)[0] > height - 3 for f in surfaces)
            )
            if b.section == "prism":
                extra = not hex_faces()
            return correct and (not extra)

        def flat_floor(d, at, side):
            return any(
                (
                    f["normal"] @ z * side > 0.999
                    and eq(station(f["point"]), at)
                    and axis.coaxial(f["face"].Center().toTuple(), f["normal"])
                    and eq(f["face"].Area(), math.pi * d * d / 4)
                    for f in planes
                )
            )

        def axial_hole(role):
            d, depth, side = hole_spec(b, role)
            if role == "range_blind":
                return any(
                    (
                        eq(lo, 0)
                        and 16 - e.LIN <= hi <= height - 20 + e.LIN
                        and flat_floor(d, hi, -1)
                        for f in cyls(d, "int")
                        for lo, hi in (band(f),)
                    )
                )
            if role == "drill":
                tip_at = depth + d / (2 * math.tan(math.radians(59)))
                return cyl_band(d, "int", 0, depth) and any(
                    (
                        f["kind"] == "int"
                        and eq(f["semi"], 59)
                        and match(band(f), (depth, tip_at))
                        for f in e._coaxial_faces(part, axis, "cone")
                    )
                )
            if role == "sink_a":
                return (
                    cyl_band(d, "int", 2, depth)
                    and flat_floor(d, depth, -1)
                    and any(
                        (
                            f["kind"] == "int"
                            and eq(f["semi"], 45)
                            and match(band(f), (0, 2))
                            and match(radii(f), (5, 3))
                            for f in e._coaxial_faces(part, axis, "cone")
                        )
                    )
                )
            if role == "counter_b":
                return (
                    cyl_band(d, "int", height - depth, height - 3)
                    and cyl_band(10, "int", height - 3, height)
                    and flat_floor(d, height - depth, 1)
                )
            return (
                cyl_band(d, "int", height - depth, height)
                and flat_floor(d, height - depth, 1)
                if side
                else cyl_band(d, "int", 0, depth) and flat_floor(d, depth, -1)
            )

        def evaluate_role(role):
            if role in ("through", "radial"):
                return through() and (role == "through" or transverse(4, radial=True))
            if role == "diametral":
                return transverse(6)
            if role in ("flat", "flat_pair", "flat_bore", "range_flats"):
                return flats(role)
            if role in ("outer_chamfer", "outer_round"):
                return rim(role)
            if role in ("groove_rect", "groove_v", "groove_round", "range_groove"):
                return groove(role)
            return axial_hole(role)

        result = (bool(body()), *(bool(evaluate_role(role)) for role in roles.values()))
        return (bool(b.tip_length and tip()), result)

    scores = [evaluate(sign) for sign in (1, -1)]
    rank = max(((anchor, sum(values)) for anchor, values in scores))
    candidates = [votes for anchor, votes in scores if (anchor, sum(votes)) == rank]
    verdict = [all(values) for values in zip(*candidates, strict=True)]
    return [lambda passed=passed: passed for passed in verdict]
