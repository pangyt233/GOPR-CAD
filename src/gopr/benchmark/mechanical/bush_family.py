"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
import math
from .bush_family_specs import ROWS


@dataclass(frozen=True)
class Blank:
    bore: float
    hub: float
    rise: float
    flange: float = 0
    nose: float = 0
    second_flange: bool = False
    hex: bool = False

    @property
    def lower(self):
        return 8 if self.flange else 0

    @property
    def upper(self):
        return self.lower + self.rise

    @property
    def height(self):
        return self.upper + (8 if self.second_flange else 0)


STOCK = {
    "plain_bush": Blank(26, 52, 48),
    "flanged_bush": Blank(24, 48, 42, 84),
    "taper_sleeve": Blank(22, 52, 44, 76, 38),
    "hex_bush": Blank(28, 54, 42, hex=True),
    "double_flange": Blank(28, 50, 42, 86, second_flange=True),
}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
END_ROLES = {
    "groove_a",
    "groove_b",
    "arc_b",
    "round_b",
    "chamfer_a",
    "gland",
    "locating",
    "fix_a",
    "counter_a",
    "fix_b",
}
EDGE_RING = "flange_rim_ring/"
NEGATIVES = {
    "body": ({"height_delta": 3}, {"bore_delta": 2}, {"outside_delta": 2}),
    "groove_a": ({"width": 4.5}, {"depth": 2.5}, {"offset": 8}, {"swap": True}),
    "groove_b": ({"width": 5}, {"depth": 2.7}, {"offset": 9}, {"swap": True}),
    "arc_b": ({"width": 6.5}, {"depth": 2.5}, {"offset": 10}, {"swap": True}),
    "round_b": ({"size": 1.5}, {"swap": True}, {"outer": True}),
    "chamfer_a": ({"size": 1.5}, {"swap": True}, {"outer": True}),
    "chamfer_pair": ({"size": 1.2}, {"single": True}, {"outer": True}),
    "flat": ({"width": 14}, {"depth": 3}, {"offset": 3}),
    "flats": ({"width": 12}, {"depth": 2}, {"offset": 3}, {"single": True}),
    "gland": ({"width_delta": 1}, {"mean_delta": 2}, {"depth": 2.8}, {"swap": True}),
    "radial": ({"d": 5}, {"offset": 3}, {"blind": True}, {"pierce": True}),
    "radial_flat": (
        {"d": 5},
        {"offset": 3},
        {"blind": True},
        {"pierce": True},
        {"angle": 140},
        {"depth": 3},
    ),
    "locating": (
        {"d": 5},
        {"depth": 7},
        {"pcd_delta": 3},
        {"single": True},
        {"swap": True},
    ),
    "fix_a": (
        {"d": 7},
        {"pcd_delta": 3},
        {"single": True},
        {"blind": True},
        {"irregular": True},
    ),
    "fix_b": (
        {"d": 6},
        {"pcd_delta": 3},
        {"single": True},
        {"blind": True},
        {"irregular": True},
    ),
    "counter_a": (
        {"d": 6},
        {"pcd_delta": 3},
        {"single": True},
        {"seat_depth": 3},
        {"seat_d": 10},
        {"wrong_host": True},
    ),
}


def bind(case):
    name, details = ROWS[case]
    spec = STOCK[name]
    FACTS[case] = ("G01", *details)
    roles = {"G01": "body", **details}
    axial_anchor = spec.flange and (not spec.second_flange)
    has_relative_ends = (
        sum(
            (
                role in END_ROLES or role.startswith(EDGE_RING)
                for role in details.values()
            )
        )
        >= 2
    )
    paired_rim = {"round_b", "chamfer_a"}.issubset(details.values())
    CONTROLS[case] = tuple(
        (
            (fact, {"override": (fact, option)})
            for fact, role in roles.items()
            for option in NEGATIVES["fix_a" if role.startswith(EDGE_RING) else role]
            if not option.get("swap")
            or (
                (axial_anchor or has_relative_ends)
                and (not (paired_rim and role in ("round_b", "chamfer_a")))
            )
        )
    )
    if any((is_drilled(role) for role in details.values())):
        ALTERNATIVES[case] = {"phase": 17}


def is_drilled(role):
    return role in ("locating", "fix_a", "fix_b", "counter_a") or role.startswith(
        EDGE_RING
    )


for _case in ROWS:
    bind(_case)


def add_case(case, stock, details):
    if (
        case in ROWS
        or stock not in STOCK
        or (not details)
        or any(
            (
                (role not in NEGATIVES or role == "body")
                and (not role.startswith(EDGE_RING))
                for role in details.values()
            )
        )
    ):
        raise ValueError("Invalid isolated bush recipe")
    for role in details.values():
        if role.startswith(EDGE_RING):
            layout(STOCK[stock], role)
    ROWS[case] = (stock, dict(sorted(details.items())))
    bind(case)


def glands(blank):
    if not blank.flange:
        return (40 if blank.hex else 38, 3)
    return ({76: 36, 84: 38, 86: 42}[blank.flange], 4)


def layout(blank, role):
    if role.startswith(EDGE_RING):
        count, diameter, margin = role[len(EDGE_RING) :].split("/")
        count, diameter, margin = (int(count), float(diameter), float(margin))
        pitch = blank.flange - diameter - 2 * margin
        if count < 2 or diameter <= 0 or margin <= 0 or (pitch - diameter <= blank.hub):
            raise ValueError("Flange hole ring does not fit the isolated host")
        return (diameter, pitch, count, 0)
    if role == "locating":
        return (4, 40 if blank.hex else 38, 2, 0)
    if role == "fix_b":
        return (5, 70, 4, 1)
    return (
        5 if role == "counter_a" else 6,
        64 if blank.nose else 68,
        3 if role == "counter_a" else 4,
        0,
    )


def checks(case, part):
    import numpy as np
    from .prototype_checker import axis_span, cylindrical_faces, evaluator

    e = evaluator()
    stock, roles = ROWS[case]
    blank = STOCK[stock]
    axis = e.axis_of(part, {"cyl": blank.bore, "kind": "int"})
    ends = part.span(axis)
    planes = [f for f in part.faces if f["type"] == "plane"]
    length = ends[1] - ends[0]

    def eq(a, b):
        return e.within(float(a), float(b))

    def match(values, targets):
        return all((eq(a, b) for a, b in zip(values, targets, strict=True)))

    def evaluate(direction):
        start = ends[0 if direction == 1 else 1]
        z = axis.d * direction
        origin = axis.point(start)

        def position(world):
            return axis.t(world) * direction - start * direction

        def span(f):
            return tuple(sorted((direction * (t - start) for t in axis_span(axis, f))))

        def faces(d, kind):
            return cylindrical_faces(part, axis, kind, d)

        def fixed_wall(d, kind, lo, hi):
            return any((match(span(f), (lo, hi)) for f in faces(d, kind)))

        def flange_anchor():
            return fixed_wall(blank.flange, "ext", 0, 8)

        def body():
            if not eq(length, blank.height) or part.runs_line(
                axis.p, axis.d, ends[0] - 0.1, ends[1] + 0.1
            ):
                return False
            if blank.flange and (not flange_anchor()):
                return False
            if blank.second_flange and (
                not fixed_wall(blank.flange, "ext", blank.upper, blank.height)
            ):
                return False
            if blank.nose:
                for f in e._coaxial_faces(part, axis, "cone"):
                    a, b = span(f)
                    slope = math.tan(math.radians(f["semi"]))
                    tip = position(f["apex"])
                    if (
                        f["kind"] == "ext"
                        and match((a, b), (blank.lower, blank.upper))
                        and match(
                            (2 * abs(a - tip) * slope, 2 * abs(b - tip) * slope),
                            (blank.hub, blank.nose),
                        )
                    ):
                        return True
                return False
            if blank.hex:
                n = [
                    f["normal"]
                    for f in planes
                    if abs(f["normal"] @ z) < 0.001
                    and eq((f["point"] - origin) @ f["normal"], blank.hub / 2)
                    and match(span(f), (0, blank.height))
                ]
                phases = sorted(
                    (math.atan2(v @ axis.v, v @ axis.u) % math.tau for v in n)
                )
                return len(phases) == 6 and all(
                    (
                        eq(math.degrees((b - a) % math.tau), 60)
                        for a, b in zip(phases, phases[1:] + phases[:1])
                    )
                )
            bands = [span(f) for f in faces(blank.hub, "ext")]
            return bool(bands) and match(
                (min((a for a, _ in bands)), max((b for _, b in bands))),
                (blank.lower, blank.upper),
            )

        def cone_ends(size):
            found = set()
            for f in e._coaxial_faces(part, axis, "cone"):
                if f["kind"] != "int" or not eq(f["semi"], 45):
                    continue
                a, b = span(f)
                tip = position(f["apex"])
                radii = sorted((abs(a - tip), abs(b - tip)))
                if eq(b - a, size) and match(
                    radii, (blank.bore / 2, blank.bore / 2 + size)
                ):
                    if eq(a, 0):
                        found.add(0)
                    if eq(b, length):
                        found.add(1)
            return found

        def rounded():
            for f in e._coaxial_faces(part, axis, "torus"):
                if (
                    f["kind"] == "int"
                    and match((f["minor"], f["major"]), (1, blank.bore / 2 + 1))
                    and match(span(f), (length - 1, length))
                ):
                    return True
            return False

        def groove(on_b):
            width, depth, at = (4, 2, length - 7) if on_b else (3, 1.5, 6)
            return fixed_wall(
                blank.bore + 2 * depth, "int", at - width / 2, at + width / 2
            )

        def arc():
            radius = 25 / 12 + 0.75
            at = blank.upper - 8
            return any(
                (
                    match(
                        (f["minor"], f["major"], position(f["loc"])),
                        (radius, blank.hub / 2 + radius - 1.5, at),
                    )
                    and match(span(f), (at - 2.5, at + 2.5))
                    for f in e._coaxial_faces(part, axis, "torus")
                )
            )

        def gland():
            mean, width = glands(blank)
            return (
                fixed_wall(mean - width, "ext", 0, 2)
                and fixed_wall(mean + width, "int", 0, 2)
                and any(
                    (
                        eq(position(f["point"]), 2)
                        and f["normal"] @ z < -0.999
                        and eq(f["face"].Area(), math.pi * mean * width)
                        for f in planes
                    )
                )
            )

        def flats(two=False):
            width, depth = (14, 3) if two else (12, 2)
            center = (blank.lower + blank.upper) / 2
            found = [
                f["normal"]
                for f in planes
                if abs(f["normal"] @ z) < 0.001
                and eq((f["point"] - origin) @ f["normal"], blank.hub / 2 - depth)
                and match(span(f), (center - width / 2, center + width / 2))
            ]
            return found

        def radial():
            center = (blank.lower + blank.upper) / 2
            diameter = blank.hub
            found = []
            for group in e.cyl_groups(part, 4, "int"):
                ax = group["axis"]
                if abs(ax.d @ z) > 0.001 or not eq(position(ax.p), center):
                    continue
                at = origin + center * z
                if e.lines_dist(at, z, ax.p, ax.d) > e.LIN:
                    continue
                filled = part.runs_line(at, ax.d, -diameter, diameter)
                if len(filled) != 1:
                    continue
                a, b = filled[0]
                if eq(a, blank.bore / 2) and b >= diameter / 2 - 2 - e.LIN:
                    found.append(-ax.d)
                elif eq(b, -blank.bore / 2) and a <= -diameter / 2 + 2 + e.LIN:
                    found.append(ax.d)
            return found[0] if len(found) == 1 else None

        def drilled(role):
            d, pcd, n, end = layout(blank, role)
            low, high = (
                (0, 6)
                if role == "locating"
                else (
                    (2, 8)
                    if role == "counter_a"
                    else (length - 8, length) if end else (0, 8)
                )
            )
            found = []
            for g in e.cyl_groups(part, d, "int"):
                ax = g["axis"]
                if not e.parallel(ax.d, z):
                    continue
                limits = [span(f) for f in g["faces"]]
                dx, dy = ((ax.p - origin) @ v for v in (axis.u, axis.v))
                if not (
                    eq(math.hypot(dx, dy), pcd / 2)
                    and match(
                        (min((a for a, _ in limits)), max((b for _, b in limits))),
                        (low, high),
                    )
                ):
                    continue
                if role == "counter_a" and (
                    not any(
                        (
                            match(span(f), (0, 2))
                            for f in cylindrical_faces(part, ax, "int", 9)
                        )
                    )
                ):
                    continue
                center = origin + dx * axis.u + dy * axis.v
                if role == "locating":
                    if not any(
                        (
                            eq(position(f["point"]), 6)
                            and f["normal"] @ z < -0.999
                            and ax.coaxial(f["face"].Center().toTuple(), f["normal"])
                            and eq(f["face"].Area(), 4 * math.pi)
                            for f in planes
                        )
                    ):
                        continue
                else:
                    lo, hi = (length - 8, length) if end else (0, 8)
                    if part.runs_line(center, z, lo + 0.02, hi - 0.02):
                        continue
                found.append(math.atan2(dy, dx) % math.tau)
            angles = sorted(found)
            return len(angles) == n and all(
                (
                    eq(math.degrees((b - a) % math.tau), 360 / n)
                    for a, b in zip(angles, angles[1:] + angles[:1])
                )
            )

        def opposite():
            hole_dir, wall = (radial(), flats())
            return (
                hole_dir is not None and len(wall) == 1 and eq(hole_dir @ wall[0], -1)
            )

        def two_flat():
            walls = flats(True)
            return len(walls) == 2 and eq(walls[0] @ walls[1], -1)

        checks = {
            "groove_a": lambda: groove(False),
            "groove_b": lambda: groove(True),
            "arc_b": arc,
            "round_b": rounded,
            "chamfer_a": lambda: cone_ends(1) == {0},
            "chamfer_pair": lambda: cone_ends(0.8) == {0, 1},
            "flat": lambda: len(flats()) == 1,
            "flats": two_flat,
            "gland": gland,
            "radial": lambda: radial() is not None,
            "radial_flat": opposite,
        }
        results = (
            bool(body()),
            *(
                bool(checks[role]() if role in checks else drilled(role))
                for role in roles.values()
            ),
        )
        return (
            bool(blank.flange and (not blank.second_flange) and flange_anchor()),
            results,
        )

    outcomes = [evaluate(direction) for direction in (1, -1)]
    rank = max(((anchored, sum(values)) for anchored, values in outcomes))
    possible = [
        values for anchored, values in outcomes if (anchored, sum(values)) == rank
    ]
    verdict = [all(values) for values in zip(*possible, strict=True)]
    return [lambda accepted=accepted: accepted for accepted in verdict]
