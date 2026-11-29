"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
from itertools import product
import math
from .pedestal_family_specs import ROWS


@dataclass(frozen=True)
class Blank:
    foot: tuple
    boss: str
    sizes: tuple
    rise: float


STOCK = {
    "square_pedestal": Blank((90, 64, 10), "block", (32,), 34),
    "round_pedestal": Blank((88, 62, 10), "cylinder", (34,), 32),
    "pedestal_range": Blank((88, 58, 10), "cylinder", (30,), 28),
    "tapered_pedestal": Blank((92, 66, 12), "cone", (38, 28), 30),
    "hex_pedestal": Blank((96, 66, 10), "prism", (34,), 32),
}
BASE_NEGATIVES = ({"length_delta": 4}, {"boss_shift": 3}, {"height_delta": -5})
NEGATIVES = {
    "foot_step": ({"cut_width": 6.5}, {"cut_depth": 4}),
    "foot_recess": ({"cut_width": 12}, {"cut_depth": 4}, {"cut_offset": 28}),
    "under_socket": ({"cut_width": 14}, {"cut_depth": 4}, {"cut_offset": 3}),
    "boss_socket": ({"cut_width": 14}, {"cut_depth": 9}, {"cut_offset": 2}),
    "foot_fillet": ({"round_radius": 3}, {"round_count": 2}),
    "foot_fixings": ({"diameter_delta": 1}, {"pitch_delta": -4}, {"blind": True}),
    "range_fixings": ({"diameter_delta": 1}, {"pitch_delta": -6}, {"blind": True}),
    "foot_counter": ({"diameter_delta": 1}, {"pitch_delta": -4}, {"seat_delta": 1}),
    "foot_slots": ({"cut_width": 8}, {"pitch_delta": -6}, {"blind": True}),
    "boss_through": ({"diameter_delta": 1}, {"blind": True}),
    "range_through": ({"diameter_delta": 1}, {"blind": True}),
    "boss_blind": ({"diameter_delta": 1}, {"cut_depth": 22}, {"cut_offset": 2}),
    "boss_drill": ({"diameter_delta": 1}, {"cut_depth": 14}, {"angle": 100}),
    "boss_counter": ({"diameter_delta": 1}, {"seat_delta": 1}, {"blind": True}),
    "side_blind": ({"diameter_delta": 1}, {"cut_depth": 7}, {"vertical_offset": 3}),
    "boss_radial": ({"through_side": True}, {"vertical_offset": 3}, {"short": True}),
    "boss_groove": ({"cut_width": 5}, {"cut_depth": 3}, {"vertical_offset": 3}),
    "boss_flat": ({"cut_width": 15}, {"cut_depth": 3}, {"vertical_offset": 3}),
}
FACTS, CONTROLS, ALTERNATIVES = ({}, {}, {})
MARGIN_BORE = "boss_margin_bore/"


def bind(case):
    stock, facts = ROWS[case]
    FACTS[case] = ("G01", *facts)
    CONTROLS[case] = tuple(
        (("G01", {"override": ("G01", params)}) for params in BASE_NEGATIVES)
    )
    for fact, name in facts.items():
        choices = (
            (
                {"diameter_delta": 1},
                {"shallow": True},
                {"thin": True},
                {"cut_offset": 2},
            )
            if name.startswith(MARGIN_BORE)
            else NEGATIVES[name]
        )
        for params in choices:
            if (
                name == "boss_blind"
                and params.get("cut_depth") == STOCK[stock].rise - 8
            ):
                params = {"cut_depth": STOCK[stock].rise - 6}
            CONTROLS[case] += ((fact, {"override": (fact, params)}),)
    if stock == "pedestal_range":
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
                name not in NEGATIVES and (not name.startswith(MARGIN_BORE))
                for name in details.values()
            )
        )
    ):
        raise ValueError("Invalid or duplicate held-out pedestal recipe")
    for name in details.values():
        if name.startswith(MARGIN_BORE):
            if stock != "pedestal_range":
                raise ValueError(
                    "Bore margin is only supported on the isolated range pedestal"
                )
            d, minimum, margin = bore_margin(name)
            if (
                d <= 0
                or min(minimum, margin) <= 2
                or minimum + margin > STOCK[stock].rise
            ):
                raise ValueError("No valid blind bore lies in the isolated range")
    ROWS[case] = (stock, dict(sorted(details.items())))
    bind(case)


def foot_holes(name, l, w, alternate=False, pitch_delta=0):
    if name == "foot_counter":
        return [(0, -(w - 18 + pitch_delta) / 2), (0, (w - 18 + pitch_delta) / 2)]
    if name == "range_fixings":
        pitch_x, pitch_y = (65, 37) if alternate else (63, 36)
    else:
        pitch_x, pitch_y = (l - 20, w - 20)
    return [
        (x * (pitch_x + pitch_delta) / 2, y * pitch_y / 2)
        for x, y in product((-1, 1), repeat=2)
    ]


def bore_margin(name):
    return tuple(map(float, name[len(MARGIN_BORE) :].split("/")))


def checks(case, part):
    import numpy as np
    from .plate_checks import frame, measured_pocket
    from .prototype_checker import evaluator, face_bounds

    e = evaluator()
    stock, facts = ROWS[case]
    blank = STOCK[stock]
    base_l, base_w, deck = blank.foot
    origin, axes, dims = frame(part)
    l, w, top = dims
    plans = [f for f in part.faces if f["type"] == "plane"]

    def eq(a, b):
        return e.within(float(a), float(b))

    def evaluate(origin, axes):
        u, v, z = axes
        line = e.Axis(origin, z)
        rise = top - deck

        def coords(p):
            return (np.asarray(p) - origin) @ axes.T

        def bounds(face):
            return face_bounds(face, origin, axes)

        def normal_faces(level, direction=1):
            return [
                f
                for f in plans
                if eq(coords(f["point"])[2], level)
                and f["normal"] @ z * direction > 0.999
            ]

        def boss_walls():
            return [
                f
                for f in plans
                if abs(f["normal"] @ z) < 0.001
                and eq(bounds(f)[0][2], deck)
                and eq(bounds(f)[1][2], top)
            ]

        def body():
            valid_rise = (
                24 - e.LIN <= rise <= 32 + e.LIN
                if stock == "pedestal_range"
                else eq(rise, blank.rise)
            )
            if not all(
                (
                    eq(l, base_l),
                    eq(w, base_w),
                    valid_rise,
                    normal_faces(0, -1),
                    normal_faces(deck),
                )
            ):
                return False
            sides = [
                f
                for f in plans
                if abs(f["normal"] @ z) < 0.001 and eq(bounds(f)[0][2], 0)
            ]
            for axis, extent in ((u, base_l), (v, base_w)):
                if not all(
                    (
                        any(
                            (
                                f["normal"] @ axis * s > 0.999
                                and eq((f["point"] - origin) @ axis, s * extent / 2)
                                for f in sides
                            )
                        )
                        for s in (-1, 1)
                    )
                ):
                    return False
            if blank.boss == "cylinder":
                faces = [
                    f
                    for f in e._coaxial_faces(part, line, "cyl")
                    if f["kind"] == "ext" and eq(f["r"] * 2, blank.sizes[0])
                ]
                return (
                    bool(faces)
                    and eq(min((bounds(f)[0][2] for f in faces)), deck)
                    and eq(max((bounds(f)[1][2] for f in faces)), top)
                )
            if blank.boss == "cone":
                start, end = blank.sizes
                for f in e._coaxial_faces(part, line, "cone"):
                    a, b = bounds(f)
                    apex = coords(f["apex"])[2]
                    slope = math.tan(math.radians(f["semi"]))
                    if (
                        f["kind"] == "ext"
                        and eq(a[2], deck)
                        and eq(b[2], top)
                        and eq(2 * abs(deck - apex) * slope, start)
                        and eq(2 * abs(top - apex) * slope, end)
                    ):
                        return True
                return False
            count = 4 if blank.boss == "block" else 6
            faces = [
                f
                for f in boss_walls()
                if eq((f["point"] - origin) @ f["normal"], blank.sizes[0] / 2)
            ]
            angles = sorted(
                (math.atan2(f["normal"] @ v, f["normal"] @ u) % math.tau for f in faces)
            )
            if len(angles) != count or not all(
                (
                    eq(math.degrees((b - a) % math.tau), 360 / count)
                    for a, b in zip(angles, angles[1:] + angles[:1])
                )
            ):
                return False
            if count == 4:
                return all(
                    (
                        abs(f["normal"] @ u) > 0.999 or abs(f["normal"] @ v) > 0.999
                        for f in faces
                    )
                )
            return any((abs(f["normal"] @ v) > 0.999 for f in faces))

        def recess(length, width, depth, offset, surface, under=False):
            p0, base = (origin, axes)
            if under:
                p0, base = (origin + deck * z, axes * np.array([[1], [-1], [-1]]))
            for face in plans:
                if face["normal"] @ base[2] <= 0.999 or not eq(
                    (face["point"] - p0) @ base[2], surface - depth
                ):
                    continue
                value = measured_pocket(part, p0, base, surface, face, 0)
                if value and all(
                    (
                        eq(a, b)
                        for a, b in zip(
                            (abs(value[0]), *value[1:]),
                            (offset, 0, length, width, depth),
                        )
                    )
                ):
                    return True
            return False

        def bore_spans(d, vertical=True):
            records = []
            for group in e.cyl_groups(part, d, "int"):
                axis = group["axis"]
                if e.parallel(axis.d, z) != vertical:
                    continue
                limits = [bounds(f) for f in group["faces"]]
                lo = np.min([a for a, _ in limits], axis=0)
                hi = np.max([b for _, b in limits], axis=0)
                sweep = sum((f["u"][1] - f["u"][0] for f in group["faces"]))
                records.append((axis, coords(axis.p), lo, hi, sweep))
            return records

        def axial_walls(d, a, b):
            return [
                p
                for _, p, lo, hi, sweep in bore_spans(d)
                if eq(lo[2], a) and eq(hi[2], b) and eq(sweep, math.tau)
            ]

        def center_wall(d, a, b):
            return any((eq(p[0], 0) and eq(p[1], 0) for p in axial_walls(d, a, b)))

        def complete_z(x, y):
            return not part.runs_line(origin + x * u + y * v, z, -0.1, top + 0.1)

        def fillet():
            found = set()
            for f in part.faces:
                if (
                    f["type"] != "cyl"
                    or f["kind"] != "ext"
                    or (not eq(f["r"], 2))
                    or (not e.parallel(f["dir"], z))
                ):
                    continue
                x, y, _ = coords(f["loc"])
                lo, hi = bounds(f)
                if (
                    eq(abs(x), l / 2 - 2)
                    and eq(abs(y), w / 2 - 2)
                    and eq(lo[2], 0)
                    and eq(hi[2], deck)
                ):
                    if eq(f["face"].Area(), math.pi * deck):
                        found.add((x > 0, y > 0))
            return len(found) == 4

        def step():
            for f in normal_faces(deck - 3):
                lo, hi = bounds(f)
                if (
                    eq(hi[0] - lo[0], l)
                    and eq(hi[1] - lo[1], 5)
                    and any((eq(abs(t), w / 2) for t in (lo[1], hi[1])))
                    and eq(f["face"].Area(), 5 * l)
                ):
                    return True
            return False

        def fixings(name):
            upper = deck - 3 if name == "foot_counter" else deck
            bores = axial_walls(6, 0, upper)
            if name == "range_fixings":
                if len(bores) != 4:
                    return False
                px, py = (
                    max((abs(p[0]) for p in bores)),
                    max((abs(p[1]) for p in bores)),
                )
                if not (
                    60 - e.LIN <= 2 * px <= 66 + e.LIN
                    and 34 - e.LIN <= 2 * py <= 38 + e.LIN
                ):
                    return False
                targets = [(x * px, y * py) for x, y in product((-1, 1), repeat=2)]
            else:
                targets = foot_holes(name, base_l, base_w)
            if len(bores) != len(targets) or not all(
                (
                    any((eq(p[0], x) and eq(p[1], y) for p in bores))
                    and complete_z(x, y)
                    for x, y in targets
                )
            ):
                return False
            if name != "foot_counter":
                return True
            recesses = axial_walls(10, deck - 3, deck)
            return len(recesses) == len(targets) and all(
                (
                    any((eq(p[0], x) and eq(p[1], y) for p in recesses))
                    for x, y in targets
                )
            )

        def slots():
            station = base_w / 2 - 8
            ends = [(x, y) for x, y in product((-5, 5), (-station, station))]
            caps = [
                p
                for _, p, lo, hi, sweep in bore_spans(6)
                if eq(lo[2], 0) and eq(hi[2], deck) and eq(sweep, math.pi)
            ]
            if len(caps) != 4 or not all(
                (any((eq(p[0], x) and eq(p[1], y) for p in caps)) for x, y in ends)
            ):
                return False
            for y in (-station, station):
                if not all((complete_z(x, y) for x in (-5, 0, 5))):
                    return False
                for s in (-1, 1):
                    if not any(
                        (
                            eq(f["normal"] @ v, -s)
                            and eq(coords(f["point"])[1], y + 3 * s)
                            and eq(bounds(f)[0][0], -5)
                            and eq(bounds(f)[1][0], 5)
                            and eq(bounds(f)[0][2], 0)
                            and eq(bounds(f)[1][2], deck)
                            for f in plans
                        )
                    ):
                        return False
            return True

        def top_bore(name):
            back = 3 if "under_socket" in facts.values() else 0
            if name == "boss_blind":
                level = deck + 8
                return center_wall(10, level, top) and any(
                    (
                        eq(f["face"].Area(), 25 * math.pi)
                        and all(
                            (eq(t, 0) for t in coords(f["face"].Center().toTuple())[:2])
                        )
                        for f in normal_faces(level)
                    )
                )
            if name == "boss_drill":
                level = top - 12
                tip = 3 / math.tan(math.radians(59))
                return center_wall(6, level, top) and any(
                    (
                        f["kind"] == "int"
                        and eq(f["semi"], 59)
                        and eq(bounds(f)[0][2], level - tip)
                        and eq(bounds(f)[1][2], level)
                        for f in e._coaxial_faces(part, line, "cone")
                    )
                )
            if not complete_z(0, 0):
                return False
            if name == "boss_counter":
                return center_wall(8, back, top - 4) and center_wall(14, top - 4, top)
            return center_wall(10 if name == "boss_through" else 12, back, top)

        def range_blind(name):
            d, minimum, margin = bore_margin(name)
            for _, p, lo, hi, sweep in bore_spans(d):
                floor = lo[2]
                if (
                    eq(p[0], 0)
                    and eq(p[1], 0)
                    and eq(hi[2], top)
                    and eq(sweep, math.tau)
                    and (top - floor >= minimum - e.LIN)
                    and (floor - deck >= margin - e.LIN)
                    and any(
                        (
                            eq(f["face"].Area(), math.pi * d * d / 4)
                            and all(
                                (
                                    eq(t, 0)
                                    for t in coords(f["face"].Center().toTuple())[:2]
                                )
                            )
                            for f in normal_faces(floor)
                        )
                    )
                ):
                    return True
            return False

        def side_blind():
            for ax, p, lo, hi, sweep in bore_spans(4, False):
                if (
                    abs(ax.d @ z) > 0.001
                    or not eq(p[2], deck + 8)
                    or (not eq(sweep, math.tau))
                ):
                    continue
                r = blank.sizes[0] / 2
                for face in boss_walls():
                    n = face["normal"]
                    center = origin + (deck + 8) * z + r * n
                    if (
                        not e.parallel(n, ax.d)
                        or not eq((face["point"] - origin) @ n, r)
                        or (not ax.coaxial(center, n))
                    ):
                        continue
                    t = ax.t(center)
                    positions = [
                        ax.t(vertex.toTuple())
                        for group in e.cyl_groups(part, 4, "int")
                        if group["axis"].coaxial(center, n)
                        for face in group["faces"]
                        for vertex in face["face"].Vertices()
                    ]
                    if (
                        positions
                        and eq(max(positions) - min(positions), 5)
                        and any((eq(s, t) for s in (min(positions), max(positions))))
                    ):
                        floor = center - 5 * n
                        if any(
                            (
                                f["normal"] @ n > 0.999
                                and eq((f["point"] - floor) @ n, 0)
                                and (
                                    np.linalg.norm(
                                        np.asarray(f["face"].Center().toTuple()) - floor
                                    )
                                    <= e.LIN
                                )
                                and eq(f["face"].Area(), 4 * math.pi)
                                for f in plans
                            )
                        ):
                            return True
            return False

        def radial():
            if not top_bore("boss_radial"):
                return False
            height = deck + rise / 2
            for ax, p, _, _, _ in bore_spans(4, False):
                if not eq(p[2], height) or not ax.coaxial(origin + height * z, ax.d):
                    continue
                r = blank.sizes[0] / 2
                storage = part.runs_line(origin + height * z, ax.d, -r - 0.1, r + 0.1)
                if len(storage) == 1 and any(
                    (
                        eq(a, t) and eq(b, s)
                        for a, b in storage
                        for t, s in ((-r, -6), (6, r))
                    )
                ):
                    return True
            return False

        def flat():
            for f in plans:
                n = f["normal"]
                lo, hi = bounds(f)
                x0 = (f["point"] - origin) @ n
                if (
                    abs(n @ z) < 0.001
                    and eq(x0, 13)
                    and eq(hi[2] - lo[2], 12)
                    and eq((hi[2] + lo[2]) / 2, deck + rise / 2)
                ):
                    return True
            return False

        def groove():
            for f in e._coaxial_faces(part, line, "cyl"):
                a, b = bounds(f)
                if (
                    f["kind"] == "ext"
                    and eq(f["r"], 15)
                    and eq(a[2], deck + 7)
                    and eq(b[2], deck + 11)
                ):
                    return True
            return False

        verifier = {
            "foot_recess": lambda: recess(10, 22, 3, 32, deck),
            "under_socket": lambda: recess(12, 12, 3, 0, deck, True),
            "boss_socket": lambda: recess(12, 12, 7, 0, top),
            "foot_fillet": fillet,
            "foot_step": step,
            "foot_slots": slots,
            "boss_radial": radial,
            "side_blind": side_blind,
            "boss_flat": flat,
            "boss_groove": groove,
        }
        results = [bool(body())]
        for name in facts.values():
            if name in verifier:
                result = verifier[name]()
            elif name in ("foot_fixings", "range_fixings", "foot_counter"):
                result = fixings(name)
            elif name.startswith(MARGIN_BORE):
                result = range_blind(name)
            else:
                result = top_bore(name)
            results.append(bool(result))
        return results

    normal = axes[2]
    result = evaluate(origin, axes)
    if not all(result):
        flipped = axes * np.array([[1], [-1], [-1]])
        result = max((result, evaluate(origin + top * normal, flipped)), key=sum)
    return [lambda passed=passed: passed for passed in result]
