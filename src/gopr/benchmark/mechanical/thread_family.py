"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
import math
from .thread_family_specs import ROWS


@dataclass(frozen=True)
class Blank:
    diameter: float
    height: float
    pitch: float
    span: float
    shoulder_d: float = 0
    shoulder_h: float = 0
    bore: float = 0
    hex: bool = False
    opposite: bool = False


STOCK = {
    "thread_stud": Blank(30, 80, 2, 22),
    "thread_shouldered": Blank(24, 72, 2, 18, 42, 44),
    "double_thread_rod": Blank(34, 86, 3, 24, opposite=True),
    "threaded_bush": Blank(48, 52, 2, 18, bore=24),
    "hex_thread_bush": Blank(50, 54, 2.5, 20, bore=26, hex=True),
}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
NEGATIVES = {
    "body": (
        {"cosmetic": True},
        {"left": True},
        {"pitch_delta": 0.5},
        {"span_delta": -3},
    ),
    "relief": ({"width": 5}, {"root_delta": 2}, {"gap": 2}),
    "flats": ({"width": 12}, {"depth": 2}, {"offset": 3}, {"single": True}),
    "flat_bore": ({"width": 12}, {"d": 6}, {"angle": 25}, {"offset": 3}),
    "arc": ({"width": 6}, {"depth": 2}, {"offset": 3}),
    "sink": ({"d": 7}, {"depth": 14}, {"head": 13}, {"angle": 110}),
    "chamfer": ({"size": 1.6}, {"both": True}),
    "cross": ({"d": 6}, {"offset": 3}, {"blind": True}),
    "through": ({"d": 11}, {"offset": 2}, {"blind": True}),
    "blind": ({"d": 9}, {"depth": 16}, {"offset": 2}),
    "internal_groove": ({"width": 5}, {"root_delta": 1}, {"offset": 3}),
    "external_groove": ({"width": 5}, {"depth": 3}, {"offset": 3}),
    "bore_chamfer": ({"size": 1.2}, {"wrong_host": True}),
    "oil": ({"d": 5}, {"offset": 3}, {"blind": True}, {"pierce": True}),
    "locating": ({"d": 5}, {"depth": 7}, {"pitch_delta": 2}, {"single": True}),
    "index": ({"width": 14}, {"depth": 3}, {"offset": 3}, {"single": True}),
}


def bind(case):
    stock, roles = ROWS[case]
    all_roles = {"G01": "body", **roles}
    FACTS[case] = tuple(all_roles)
    controls = []
    for fact, role in all_roles.items():
        for params in NEGATIVES[role]:
            if (
                stock in ("double_thread_rod", "thread_shouldered")
                and "pitch_delta" in params
            ):
                params = {"pitch_delta": 1}
            controls.append((fact, {"override": (fact, params)}))
    CONTROLS[case] = tuple(controls)


for _case in ROWS:
    bind(_case)


def add_case(case, stock, roles):
    if (
        case in ROWS
        or stock not in STOCK
        or (not roles)
        or any((r not in NEGATIVES or r == "body" for r in roles.values()))
    ):
        raise ValueError("Invalid isolated helical recipe")
    ROWS[case] = (stock, dict(sorted(roles.items())))
    bind(case)


def tip_depth(pitch):
    return 5 * math.sqrt(3) * pitch / 16


def checks(case, part):
    stock, roles = ROWS[case]
    return machining_checks(part, STOCK[stock], roles)


def machining_checks(
    part, b, roles, *, spline=None, relief_dims=None, blind_depth=14, locating_pcd=None
):
    import numpy as np
    from .prototype_checker import axis_span, cylindrical_faces, evaluator, stock

    e = evaluator()
    selector = (
        {"cyl": b.bore, "kind": "int"} if b.hex else stock(b.shoulder_d or b.diameter)
    )
    axis = e.axis_of(part, selector)
    limits = part.span(axis)
    height = limits[1] - limits[0]
    planes = [f for f in part.faces if f["type"] == "plane"]

    def eq(a, v, tolerance=None):
        return (
            e.within(float(a), float(v))
            if tolerance is None
            else e.within(float(a), float(v), tolerance)
        )

    def matches(a, v):
        return all((eq(x, y) for x, y in zip(a, v, strict=True)))

    def evaluate(sign):
        start = limits[0 if sign == 1 else 1]
        origin = axis.point(start)
        z = sign * axis.d

        def station(world):
            return sign * (axis.t(world) - start)

        def window(f):
            return tuple(sorted((sign * (t - start) for t in axis_span(axis, f))))

        def cylinders(d, kind):
            return cylindrical_faces(part, axis, kind, d)

        def has_band(d, kind, lo, hi):
            return any((matches(window(f), (lo, hi)) for f in cylinders(d, kind)))

        def spans(faces):
            positions = [
                tuple(sorted((sign * (t - start) for t in e._cyl_interval(axis, f))))
                for f in faces
            ]
            return (
                (min((lo for lo, _ in positions)), max((hi for _, hi in positions)))
                if positions
                else None
            )

        def phase(radius, direction, start_pos, end_pos, width, discard=None):
            a, b = sorted((start + sign * start_pos, start + sign * end_pos))
            a, b = (a + 0.05, b - 0.05)
            segments = part.runs_line(axis.point(0, radius, direction), axis.d, a, b)
            return [
                (s + t) / 2
                for s, t in segments
                if s > a + 1e-05
                and t < b - 1e-05
                and eq(t - s, width, 0.06)
                and (
                    discard is None
                    or all(
                        (
                            not discard[0] < sign * (x - start) < discard[1]
                            for x in (s, t)
                        )
                    )
                )
            ]

        def thread(
            pitch, low, high, internal=False, notch=None, check_second_azimuth=False
        ):
            minor = b.bore / 2 if internal else b.diameter / 2 - tip_depth(pitch)
            major = b.bore / 2 + tip_depth(pitch) if internal else b.diameter / 2
            root = major if internal else minor
            interval = spans(cylinders(2 * root, "int" if internal else "ext"))
            rad = minor + 0.2165065 * pitch if internal else major - 0.3247595 * pitch
            if interval is None and internal:
                phases = tuple((i * math.tau / 12 for i in range(12)))

                def material(physical_angle, level, radius):
                    return part.inside(
                        axis.point(start + sign * level, radius, physical_angle)
                    )

                if (
                    not all((material(a, low - 0.05, rad) for a in phases))
                    or all((material(a, low + 0.05, rad) for a in phases))
                    or all((material(a, high - 0.05, rad) for a in phases))
                    or (
                        not all(
                            (material(a, high - pitch, major + 0.04) for a in phases)
                        )
                    )
                    or all((material(a, high - pitch, major - 0.04) for a in phases))
                ):
                    return False
            elif interval is None or not matches(interval, (low, high)):
                return False

            def confirm_azimuth(direction):
                first = phase(rad, direction, low, high, pitch / 2, notch)
                second = phase(
                    rad, direction + math.pi / 2, low, high, pitch / 2, notch
                )
                if len(first) < 4 or len(second) < 4:
                    return False
                for gap in np.diff(first):
                    turns = round(gap / pitch) if notch else 1
                    if turns < 1 or not eq(gap, turns * pitch, 0.015):
                        return False
                middle = first[len(first) // 2]
                nearest = min(second, key=lambda t: abs(t - middle))
                if not eq((nearest - middle) / pitch % 1, 0.25, 0.08):
                    return False
                heights = (
                    (minor + 0.04, rad + 0.18)
                    if internal
                    else (rad + 0.18, major - 0.04)
                )
                for r in heights:
                    expected = (
                        pitch / 4 + 2 * (r - minor) / math.sqrt(3)
                        if internal
                        else pitch / 8 + 2 * (major - r) / math.sqrt(3)
                    )
                    if len(phase(r, direction, low, high, expected, notch)) < 4:
                        return False
                return True

            return confirm_azimuth(0) or (
                check_second_azimuth and confirm_azimuth(math.pi / 8)
            )

        def hexagon():
            ns = []
            for f in planes:
                n = f["normal"]
                if (
                    abs(n @ z) < 0.001
                    and eq((f["point"] - origin) @ n, b.diameter / 2)
                    and matches(window(f), (0, height))
                ):
                    ns.append(math.atan2(n @ axis.v, n @ axis.u) % math.tau)
            ns.sort()
            return len(ns) == 6 and all(
                (
                    eq(math.degrees((v - a) % math.tau), 60)
                    for a, v in zip(ns, ns[1:] + ns[:1])
                )
            )

        def base_body():
            if not eq(height, b.height):
                return False
            if b.hex and (not hexagon()):
                return False
            if b.shoulder_h:
                shoulder = spans(cylinders(b.shoulder_d, "ext"))
                host = spans(cylinders(b.diameter, "ext"))
                if (
                    not shoulder
                    or not host
                    or (not eq(shoulder[1], b.shoulder_h))
                    or (not eq(host[0], b.shoulder_h))
                ):
                    return False
            if b.bore and part.runs_line(
                axis.p, axis.d, limits[0] - 0.05, limits[1] + 0.05
            ):
                return False
            return True

        def floor(d, at, ax=axis):
            return any(
                (
                    eq(station(f["point"]), at)
                    and f["normal"] @ z < -0.999
                    and ax.coaxial(f["face"].Center().toTuple(), f["normal"])
                    and eq(f["face"].Area(), math.pi * d * d / 4)
                    for f in planes
                )
            )

        def bevel(role):
            inner = role in ("sink", "bore_chamfer")
            radius = (
                (b.bore / 2 if role == "bore_chamfer" else 3)
                if inner
                else (b.shoulder_d or b.diameter) / 2
            )
            depth = {"sink": 3, "bore_chamfer": 0.8, "chamfer": 1}[role]
            profile = (radius + depth, radius) if inner else (radius - depth, radius)
            accepted = False
            for f in e._coaxial_faces(part, axis, "cone"):
                if f["kind"] != ("int" if inner else "ext") or not eq(f["semi"], 45):
                    continue
                a, t = window(f)
                tip = station(f["apex"])
                if matches((a, t), (0, depth)) and matches(
                    (abs(a - tip), abs(t - tip)), profile
                ):
                    accepted = True
                if role == "chamfer" and matches((a, t), (height - 1, height)):
                    return False
            return accepted

        def transverse(d, at, oil=False, normals=()):
            good = 0
            radius = (b.shoulder_d or b.diameter) / 2
            point = origin + at * z
            for g in e.cyl_groups(part, d, "int"):
                line = g["axis"]
                if (
                    abs(line.d @ z) > 0.001
                    or not eq(station(line.p), at)
                    or e.lines_dist(point, z, line.p, line.d) > e.LIN
                    or (not all((e.parallel(line.d, n) for n in normals)))
                ):
                    continue
                runs = part.runs_line(point, line.d, -2 * radius, 2 * radius)
                if oil:
                    expected = ((-radius, -b.bore / 2), (b.bore / 2, radius))
                    good += len(runs) == 1 and any(
                        (matches(runs[0], row) for row in expected)
                    )
                else:
                    good += not runs
            return good == 1

        def flats(role):
            index = role == "index"
            at, w, depth = (18, 12, 2) if index else (24, 14, 3)
            radius = (b.shoulder_d or b.diameter) / 2
            faces = [
                f["normal"]
                for f in planes
                if abs(f["normal"] @ z) < 0.001
                and eq((f["point"] - origin) @ f["normal"], radius - depth)
                and matches(window(f), (at - w / 2, at + w / 2))
            ]
            return (
                len(faces) == 2
                and eq(faces[0] @ faces[1], -1)
                and (role != "flat_bore" or transverse(5, 24, normals=faces))
            )

        def locating():
            positions = []
            for g in e.cyl_groups(part, 4, "int"):
                ax = g["axis"]
                if not e.parallel(ax.d, z) or not any(
                    (matches(window(f), (0, 6)) for f in g["faces"])
                ):
                    continue
                delta = ax.p - origin
                projection = delta - z * (delta @ z)
                if eq(
                    np.linalg.norm(projection),
                    locating_pcd / 2 if locating_pcd else 20 if b.hex else 19,
                ) and floor(4, 6, ax):
                    positions.append(projection)
            return len(positions) == 2 and eq(
                np.linalg.norm(positions[0] + positions[1]), 0
            )

        def arc():
            radius = 25 / 12 + 0.75
            return any(
                (
                    matches(
                        (f["minor"], f["major"], station(f["loc"])),
                        (radius, b.diameter / 2 + radius - 1.5, 8),
                    )
                    and matches(window(f), (5.5, 10.5))
                    for f in e._coaxial_faces(part, axis, "torus")
                )
            )

        def relief():
            if spline is not None:
                if spline_span is None or relief_dims is None:
                    return False
                width, diameter = relief_dims
                end = height - spline_span
                return has_band(diameter, "ext", end - width, end)
            width, diameter = (3, 20) if b.shoulder_h else (4, 28 if b.opposite else 24)
            end = b.height - b.span
            root = spans(cylinders(b.diameter - 2 * tip_depth(b.pitch), "ext"))
            return bool(
                root
                and eq(root[0], end)
                and has_band(diameter, "ext", end - width, end)
            )

        def verify(role):
            if role in ("flats", "flat_bore", "index"):
                return flats(role)
            if role in ("chamfer", "bore_chamfer"):
                return bevel(role)
            if role == "sink":
                return bevel(role) and has_band(6, "int", 3, 12) and floor(6, 12)
            if role == "blind":
                return has_band(8, "int", 0, blind_depth) and floor(8, blind_depth)
            if role == "through":
                return has_band(10, "int", 0, height) and (
                    not part.runs_line(
                        axis.p, axis.d, limits[0] - 0.05, limits[1] + 0.05
                    )
                )
            if role == "relief":
                return relief()
            if role == "arc":
                return arc()
            if role == "external_groove":
                return has_band(b.diameter - 4, "ext", 5, 9)
            if role == "internal_groove":
                return has_band(b.bore + 4, "int", 6, 10)
            if role in ("cross", "oil"):
                return transverse(
                    4 if role == "oil" else 5,
                    18 if role == "oil" else 24,
                    oil=role == "oil",
                )
            if role == "locating":
                return locating()
            raise ValueError("Unknown threaded-part engineering fact")

        spline_span = None
        if spline is not None:
            spline_span = spline(part, axis, start + sign * height, sign)
            anchor = spline_span is not None
            base = base_body() and anchor
        else:
            end_b = thread(b.pitch, b.height - b.span, b.height, internal=bool(b.bore))
            interrupted = (5.5, 10.5) if "arc" in roles.values() else None
            end_a = (
                thread(
                    2,
                    0,
                    18,
                    notch=interrupted,
                    check_second_azimuth="chamfer" in roles.values(),
                )
                if b.opposite
                else True
            )
            anchor = end_b or (b.opposite and end_a)
            base = base_body() and end_a and end_b
        facts = (bool(base), *(bool(verify(role)) for role in roles.values()))
        return (bool(anchor), facts)

    result = max((evaluate(1), evaluate(-1)), key=lambda row: (row[0], sum(row[1])))[1]
    return [lambda passed=passed: passed for passed in result]
