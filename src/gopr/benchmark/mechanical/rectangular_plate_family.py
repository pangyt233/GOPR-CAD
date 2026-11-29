"""Mechanical requirement checks and fixed case parameters."""

from dataclasses import dataclass
from itertools import product
import math
from .disc_specs import HEXAGON, ROUND
from .linear_plate_specs import CAPSULE, KEYED_RAIL, ONE_ROUND, RAIL_RANGE, ROUND_BAR


@dataclass(frozen=True)
class Detail:
    operation: str
    values: tuple


DETAILS = {
    "recess": Detail("pocket", (22, 14, 5, 0, 0, False, 0)),
    "cavity": Detail("pocket", (24, 16, 5, 0, 0, False, 8)),
    "under": Detail("pocket", (10, 10, 5, 0, 30, True, 0)),
    "offset": Detail("pocket", (16, 10, 4, 2, 30, False, 0)),
    "rebate": Detail("step", (6, 4, 0)),
    "ledge": Detail("step", (10, 4, 4)),
    "corners": Detail("fillet", (2,)),
    "pattern": Detail("holes", (5, 36, 24)),
    "pair": Detail("holes", (5, 30, 0)),
    "through": Detail("bore", (14, 0, None, False)),
    "counter": Detail("bore", (10, 0, ("counterbore", 18, 4), False)),
    "drill": Detail("bore", (8, 7, ("drill", 118, 0), False)),
    "sink": Detail("bore", (8, 0, ("countersink", 16, 90), True)),
    "hex": Detail("hex", (18, 6)),
    "slot": Detail("slot", (28, 8)),
    "vslot": Detail("vslot", (24, 8, 2, 90)),
    "entry": Detail("open_slot", (18, 8, 4)),
    "side": Detail("side_bore", (5, 0)),
    "rim_chamfer": Detail("rim", (1, False)),
    "rim_fillet": Detail("rim", (2, True)),
    "annulus": Detail("annulus", (48, 4, 2)),
    "margin": Detail("polar", (6, 6, 76, None)),
    "polar_round": Detail("polar", (6, 5, 68, None)),
    "polar_hex": Detail("polar", (6, 5, 66, None)),
    "polar_counter_round": Detail("polar", (5, 4, 68, (9, 3))),
    "polar_counter_hex": Detail("polar", (5, 4, 66, (9, 3))),
    "square_end_under": Detail("pocket", (10, 10, 5, 0, -29, True, 0)),
    "square_end_offset": Detail("pocket", (16, 10, 4, 2, -29, False, 0)),
    "short_rect_pattern": Detail("holes", (5, 27, 11)),
    "short_pair": Detail("holes", (5, 29, 0)),
    "capsule_under": Detail("pocket", (10, 10, 5, 0, 26, True, 0)),
    "capsule_offset": Detail("pocket", (16, 10, 4, 2, 26, False, 0)),
    "capsule_rect_pattern": Detail("holes", (5, 32, 11)),
    "capsule_pair": Detail("holes", (5, 26, 0)),
    "rail_rebate": Detail("rail_step", (5, 10)),
    "rail_under": Detail("pocket", (18, 10, 3, 0, 32, True, 0)),
    "rail_slot": Detail("rail_slot", (36, 7)),
    "rail_holes": Detail("holes", (5, 46, 0)),
    "twin_slot": Detail("parallel_slots", (42, 5, 8)),
    "bar_slot": Detail("slot", (54, 8)),
    "end_blind_bore": Detail("end_bore", (8, 15)),
    "bar_rebate": Detail("step", (5, 3, 0)),
    "side_pair": Detail("side_pair", (5, 32)),
    "round_bar_end_holes": Detail("holes", (5, 46, 0)),
    "keyed_end_holes": Detail("holes", (5, 54, 0)),
    "open_vee": Detail("open_vee", (10, 3, 90)),
    "end_fillet": Detail("fillet", (2,)),
    "bar_under": Detail("pocket", (20, 12, 4, 0, 0, True, 0)),
}
ROWS = {
    "R069": {"G02": "drill", "G03": "pattern", "G04": "corners"},
    "R073": {"G02": "hex", "G03": "ledge"},
    "R076": {"G02": "vslot", "G04": "under", "G05": "corners"},
    "R079": {"G02": "counter", "G03": "pair", "G04": "corners"},
    "R083": {"G02": "recess", "G04": "offset", "G05": "corners"},
    "S199": {"G02": "recess", "G04": "rebate"},
    "S205": {"G02": "vslot", "G04": "corners"},
    "S210": {"G02": "slot", "G03": "offset"},
    "S214": {"G02": "through", "G03": "ledge"},
    "S220": {"G02": "counter", "G03": "ledge"},
    "S223": {"G02": "cavity", "G03": "under"},
    "S229": {"G02": "hex", "G03": "pair", "G04": "rebate"},
    "S232": {"G02": "side", "G03": "rebate", "G04": "entry"},
    "S233": {"G02": "recess", "G04": "pattern", "G05": "corners"},
    "S240": {"G02": "drill", "G03": "ledge"},
    "S245": {"G02": "sink", "G03": "ledge"},
    "S248": {"G02": "vslot", "G04": "offset", "G05": "rebate"},
    "S253": {"G02": "slot", "G03": "ledge"},
    "S257": {"G02": "cavity", "G03": "under", "G04": "rebate"},
    "S260": {"G02": "cavity", "G03": "ledge"},
    "S263": {"G02": "cavity", "G03": "pair", "G04": "rebate"},
}
BOX_LAYOUTS = {}
for group, blank in (
    (ONE_ROUND, (104, 44, 16, ("square", "round"))),
    (CAPSULE, (112, 42, 14, ("round", "round"))),
    (RAIL_RANGE, (120, 38, 16, ("square", "square"))),
    (ROUND_BAR, (128, 40, 22, ("square", "round"))),
    (KEYED_RAIL, (144, 36, 24, ("square", "square"))),
):
    for case, features in group.items():
        ROWS[case] = {
            f"G{i:02d}": name for i, name in enumerate(features, 2) if name is not None
        }
        BOX_LAYOUTS[case] = blank
RECTANGULAR = set(ROWS)
for shape, suffix in ((ROUND, "round"), (HEXAGON, "hex")):
    ROWS.update(
        {
            case: {
                f"G{i:02d}": (
                    name + "_" + suffix if name in ("polar", "polar_counter") else name
                )
                for i, name in enumerate(features, 2)
                if name is not None
            }
            for case, features in shape.items()
        }
    )
FACTS = {case: ("G01", *details) for case, details in ROWS.items()}


def cuts(name):
    feature = DETAILS[name]
    p = feature.values
    if feature.operation == "pocket":
        variants = [(p[0] - 2, *p[1:]), (p[0], p[1], p[2] + 1, *p[3:])]
        if p[4]:
            variants.append((*p[:4], p[4] - 3, *p[5:]))
        if p[4] < 0:
            variants.append((*p[:4], -p[4], *p[5:]))
        if p[6]:
            variants.append((*p[:6], 0))
        return variants
    if feature.operation == "step":
        variants = [(p[0] + 2, *p[1:]), (p[0], p[1] + 1, p[2])]
        if p[2]:
            variants.append((*p[:2], 0))
        return variants
    if feature.operation == "rail_step":
        return [(p[0] + 2, p[1]), (p[0], p[1] + 1)]
    if feature.operation == "holes":
        return [(p[0] + 1, *p[1:]), (p[0], p[1] - 3, p[2])]
    if feature.operation == "bore":
        variants = [(p[0] + 1, *p[1:])]
        if p[2]:
            kind, a, b = p[2]
            variants.append(
                (*p[:2], (kind, a + (12 if kind == "drill" else 2), b), p[3])
            )
        return variants
    if feature.operation == "fillet":
        return [(3,)]
    if feature.operation == "vslot":
        return [(p[0] + 2, *p[1:]), (p[0], p[1], p[2] + 0.8, p[3]), (*p[:3], 70)]
    if feature.operation == "open_slot":
        return [(p[0] + 2, *p[1:]), (p[0], p[1] + 1, p[2])]
    if feature.operation == "side_bore":
        return [(p[0] + 1, p[1]), (p[0], p[1] + 3)]
    if feature.operation == "rail_slot":
        return [(46, p[1]), (p[0], p[1] + 1)]
    if feature.operation == "parallel_slots":
        return [(p[0] - 3, *p[1:]), (p[0], p[1], p[2] - 2)]
    if feature.operation == "end_bore":
        return [(p[0] + 1, p[1]), (p[0], p[1] + 3)]
    if feature.operation == "side_pair":
        return [(p[0], p[1] - 3), (p[0] + 1, p[1])]
    if feature.operation == "open_vee":
        return [(p[0] + 2, *p[1:]), (p[0], p[1] + 1, p[2]), (*p[:2], 70)]
    if feature.operation == "rim":
        return [(p[0] + 1, p[1]), (*p, True)]
    if feature.operation == "annulus":
        return [(p[0] + 2, *p[1:]), (p[0], p[1] + 2, p[2]), (*p[:2], p[2] + 1)]
    if feature.operation == "polar":
        variants = [(p[0], p[1] - 1, *p[2:]), (*p[:2], p[2] - 4, p[3])]
        if p[3]:
            variants.append((*p[:3], (p[3][0] + 1, p[3][1])))
        return variants
    return [(p[0] + 2, *p[1:])]


def case_controls(details):
    return (("G01", {"length": 104}),) + tuple(
        (
            (fact, {"override": (fact, values)})
            for fact, name in details.items()
            for values in cuts(name)
        )
    )


CONTROLS = {case: case_controls(details) for case, details in ROWS.items()}
ALTERNATIVES = {}


def set_rail_controls(case):
    CONTROLS[case] = (("G01", {"height_override": 19}), *CONTROLS[case])
    slots = [key for key, name in ROWS[case].items() if name == "rail_slot"]
    alternative = {"height_override": 17}
    if slots:
        alternative["override"] = (slots[0], (40, 7))
    ALTERNATIVES[case] = alternative


def add_case(case, stock, details):
    """Attach an independently projected plate recipe for this process only."""
    if case in ROWS or stock not in STOCK_SHAPES:
        raise ValueError("Duplicate case or unknown stock during plate expansion")
    if not details or any((detail not in DETAILS for detail in details.values())):
        raise ValueError("Missing plate feature recipe")
    rows = dict(sorted(details.items()))
    ROWS[case] = rows
    FACTS[case] = ("G01", *rows)
    CONTROLS[case] = case_controls(rows)
    if stock in STOCK_BOXES:
        RECTANGULAR.add(case)
        if stock != "rect_plate":
            BOX_LAYOUTS[case] = STOCK_BOXES[stock]
        if stock == "rail_range":
            RAIL_RANGE[case] = ()
            set_rail_controls(case)
        if stock == "round_end_stop":
            ROUND_BAR[case] = ()
    else:
        (ROUND if stock == "round_disc" else HEXAGON)[case] = ()


STOCK_BOXES = {
    "rect_plate": (100, 64, 16, ("square", "square")),
    "one_round_plate": (104, 44, 16, ("square", "round")),
    "capsule_plate": (112, 42, 14, ("round", "round")),
    "rail_range": (120, 38, 16, ("square", "square")),
    "round_end_stop": (128, 40, 22, ("square", "round")),
    "keyed_rail": (144, 36, 24, ("square", "square")),
}
STOCK_SHAPES = set(STOCK_BOXES) | {"round_disc", "hex_disc"}


def positions(x, y):
    return sorted(product((-x, x), (-y, y) if y else (0,)))


def disc_frames(case, part):
    import numpy as np
    from .prototype_checker import evaluator

    e = evaluator()
    planes = [f for f in part.faces if f["type"] == "plane"]
    if case in ROUND:
        cylinders = [f for f in part.faces if f["type"] == "cyl" and f["kind"] == "ext"]
        if not cylinders:
            raise e.CheckError("missing cylindrical disc datum")
        lateral = max(cylinders, key=lambda f: f["r"])
        datum = e.Axis(lateral["loc"], lateral["dir"])
        lo, hi = part.span(datum)
        origin = datum.point(lo)
        height = hi - lo
        blank = e.within(2 * lateral["r"], 96.0) and e.within(height, 16.0)
        vectors = [datum.u]
        names = set(ROWS[case].values())
        if names & {"slot", "vslot", "recess", "cavity", "pair"}:
            vectors.extend((f["normal"] for f in planes))
        if "pair" in names:
            vectors.extend((g["axis"].p - origin for g in e.cyl_groups(part, 5, "int")))
        directions = []
        for vector in vectors:
            in_plane = vector - vector @ datum.d * datum.d
            if np.linalg.norm(in_plane) <= 1e-07:
                continue
            x = in_plane / np.linalg.norm(in_plane)
            for u in (x, np.cross(datum.d, x)):
                if not any((abs(u @ v) > 0.99999 for v in directions)):
                    directions.append(u)
        return (origin, datum.d, height, blank, directions)
    if not planes:
        raise e.CheckError("missing hex plate datum")
    faces = sorted(planes, key=lambda f: f["face"].Area(), reverse=True)
    normal = faces[0]["normal"]
    datum = e.Axis((0, 0, 0), normal)
    extents = part.frame_box(datum)
    h = extents[5] - extents[2]
    sides = [
        f
        for f in faces
        if abs(f["normal"] @ normal) < 0.001
        and e.within(
            max((datum.t(v.toTuple()) for v in f["face"].Vertices()))
            - min((datum.t(v.toTuple()) for v in f["face"].Vertices())),
            h,
        )
    ]
    if len(sides) < 6:
        raise e.CheckError("missing full height hex plate sidewalls")
    x = sides[0]["normal"]
    datum.u, datum.v = (x, np.cross(normal, x))
    extents = part.frame_box(datum)
    center = (
        datum.u * ((extents[0] + extents[3]) / 2)
        + datum.v * ((extents[1] + extents[4]) / 2)
        + normal * extents[2]
    )
    support = [
        f
        for f in sides
        if e.within((f["point"] - center) @ f["normal"], 45.0)
        and e.within(f["face"].Area(), h * 90 / math.sqrt(3))
    ]
    angles = sorted(
        (
            math.atan2(f["normal"] @ datum.v, f["normal"] @ datum.u) % math.tau
            for f in support
        )
    )
    blank = (
        e.within(h, 18.0)
        and len(angles) == 6
        and all(
            (
                e.within(math.degrees((b - a) % math.tau), 60.0)
                for a, b in zip(angles, angles[1:] + angles[:1])
            )
        )
    )
    return (
        center,
        normal,
        h,
        blank,
        [
            x,
            x * 0.5 + datum.v * math.sqrt(3) / 2,
            -x * 0.5 + datum.v * math.sqrt(3) / 2,
        ],
    )


def checks(case, part):
    import numpy as np
    from .plate_checks import frame, measured_pocket, slot_position, straight_bores
    from .prototype_checker import evaluator, face_bounds

    e = evaluator()
    if case in RECTANGULAR:
        origin, default_axes, dims = frame(part)
        normal, height = (default_axes[2], dims[2])
        axis_x = default_axes[0]
        length, width, expected_height, ends = BOX_LAYOUTS.get(
            case, STOCK_BOXES["rect_plate"]
        )
        height_ok = (
            14 - e.LIN <= height <= 18 + e.LIN
            if case in RAIL_RANGE
            else e.within(height, expected_height)
        )
        blank = height_ok and e.within(dims[0], length) and e.within(dims[1], width)
        if "round" in ends:
            round_centers = []
            for group in e.cyl_groups(part, width, "ext"):
                axis = group["axis"]
                p = (axis.p - origin) @ default_axes.T
                swept_area = sum((f["face"].Area() for f in group["faces"]))
                if (
                    e.parallel(axis.d, normal)
                    and e.within(p[1], 0.0)
                    and e.within(swept_area, math.pi * width / 2 * height)
                ):
                    round_centers.append(p[0])
            matches = all(
                (e.within(abs(x), (length - width) / 2) for x in round_centers)
            )
            blank = (
                blank
                and matches
                and (len(round_centers) == ends.count("round"))
                and (
                    ends.count("round") == 1 or round_centers[0] * round_centers[-1] < 0
                )
            )
            if ends.count("round") == 1 and round_centers and (round_centers[0] < 0):
                axis_x = -axis_x
        directions = [axis_x]
    else:
        origin, normal, height, blank, directions = disc_frames(case, part)

    def equal(a, b):
        return e.within(float(a), float(b))

    def observe(origin, axes):
        zdir = axes[2]
        z_axis = e.Axis(origin, zdir)
        plane = [f for f in part.faces if f["type"] == "plane"]

        def bounds(face):
            return face_bounds(face, origin, axes)

        def horizontal(z, normal):
            return [
                f
                for f in plane
                if equal((f["point"] - origin) @ zdir, z)
                and normal * (f["normal"] @ zdir) > 0.999
            ]

        def openings(d):
            through = straight_bores(part, d, origin, axes)
            circles = []
            for group in e.cyl_groups(part, d, "int"):
                axis = group["axis"]
                sweep = sum((f["u"][1] - f["u"][0] for f in group["faces"]))
                if e.parallel(axis.d, zdir) and equal(sweep, math.tau):
                    circles.append(((axis.p - origin) @ axes.T)[:2])
            return [
                (x, y)
                for x, y in through
                if any((equal(x, p[0]) and equal(y, p[1]) for p in circles))
            ]

        def interior_cyl(d, a, b, x=0, y=0):
            for group in e.cyl_groups(part, d, "int"):
                axis = group["axis"]
                at = (axis.p - origin) @ axes.T
                if (
                    not e.parallel(axis.d, zdir)
                    or not equal(at[0], x)
                    or (not equal(at[1], y))
                ):
                    continue
                intervals = [bounds(f) for f in group["faces"]]
                if equal(min((lo[2] for lo, _ in intervals)), a) and equal(
                    max((hi[2] for _, hi in intervals)), b
                ):
                    return True
            return False

        def compare_holes(d, pts):
            found = openings(d)
            return len(found) == len(pts) and all(
                (any((equal(x, u) and equal(y, v) for u, v in found)) for x, y in pts)
            )

        def pocket(l, w, depth, radius, x, under, passage):
            work_origin, work_axes = (origin, axes)
            if under:
                work_origin = origin + height * zdir
                work_axes = axes * np.array([[1], [-1], [-1]])
            for f in plane:
                if f["normal"] @ work_axes[2] <= 0.999 or not equal(
                    (f["point"] - work_origin) @ work_axes[2], height - depth
                ):
                    continue
                measured = measured_pocket(
                    part, work_origin, work_axes, height, f, radius
                )
                if not measured:
                    continue
                observed_x = measured[0] if x < 0 else abs(measured[0])
                if all(
                    (
                        equal(a, b)
                        for a, b in zip(
                            (observed_x, *measured[1:]), (x, 0, l, w, depth)
                        )
                    )
                ):
                    return not passage or (
                        interior_cyl(passage, 0, height - depth)
                        and any(
                            (equal(a, 0) and equal(b, 0) for a, b in openings(passage))
                        )
                    )
            return False

        def rebate(w, depth, bore):
            for f in horizontal(height - depth, 1):
                lo, hi = bounds(f)
                run = dims[0] - dims[1] / 2 if case in ROUND_BAR else dims[0]
                if not equal(hi[0] - lo[0], run) or not equal(hi[1] - lo[1], w):
                    continue
                for s in (-1, 1):
                    if not any((equal(y, s * dims[1] / 2) for y in (lo[1], hi[1]))):
                        continue
                    y = s * (dims[1] - w) / 2
                    if not bore or (
                        compare_holes(bore, [(-26, y), (26, y)])
                        and all(
                            (
                                interior_cyl(bore, 0, height - depth, x, y)
                                for x in (-26, 26)
                            )
                        )
                    ):
                        return True
            return False

        def bore(d, depth, head, under):
            if not head:
                return compare_holes(d, [(0, 0)]) and interior_cyl(d, 0, height)
            kind, a, b = head
            if kind == "counterbore":
                return (
                    compare_holes(d, [(0, 0)])
                    and interior_cyl(d, 0, height - b)
                    and interior_cyl(a, height - b, height)
                )
            if kind == "drill":
                tip = d / 2 / math.tan(math.radians(a / 2))
                wanted = (height - depth - tip, height - depth)
            else:
                depth = (a - d) / 2 / math.tan(math.radians(b / 2))
                wanted = (0, depth)
                if not compare_holes(d, [(0, 0)]) or not interior_cyl(d, depth, height):
                    return False
            for f in e._coaxial_faces(part, z_axis, "cone"):
                lo, hi = bounds(f)
                angle = a if kind == "drill" else b
                if not all(
                    (
                        f["kind"] == "int",
                        equal(f["semi"], angle / 2),
                        equal(lo[2], wanted[0]),
                        equal(hi[2], wanted[1]),
                    )
                ):
                    continue
                if kind == "drill":
                    return interior_cyl(d, height - depth, height)
                apex = (f["apex"] - origin) @ zdir
                return equal(2 * abs(apex) * math.tan(math.radians(angle / 2)), a)
            return False

        def hexagon(d, depth):
            expected = math.sqrt(3) * d * d / 2
            for f in horizontal(height - depth, 1):
                edges = f["face"].outerWire().Edges()
                centroid = (np.asarray(f["face"].Center().toTuple()) - origin) @ axes.T
                if (
                    len(edges) != 6
                    or len(f["face"].innerWires()) != 0
                    or (not equal(f["face"].Area(), expected))
                    or (not all((equal(v, 0) for v in centroid[:2])))
                    or (
                        not all(
                            (
                                edge.geomType() == "LINE"
                                and equal(edge.Length(), d / math.sqrt(3))
                                for edge in edges
                            )
                        )
                    )
                ):
                    continue
                for edge in edges:
                    normal = np.cross(np.asarray(edge.tangentAt(0.5).toTuple()), zdir)
                    at = np.asarray(edge.Center().toTuple())
                    if not any(
                        (
                            abs(wall["normal"] @ normal) > 0.999
                            and equal((wall["point"] - at) @ normal, 0)
                            and equal(bounds(wall)[0][2], height - depth)
                            and equal(bounds(wall)[1][2], height)
                            for wall in plane
                        )
                    ):
                        break
                else:
                    return True
            return False

        def corners(radius):
            found = set()
            for f in part.faces:
                if (
                    f["type"] != "cyl"
                    or f["kind"] != "ext"
                    or (not equal(f["r"], radius))
                ):
                    continue
                lo, hi = bounds(f)
                x, y, _ = (f["loc"] - origin) @ axes.T
                if (
                    e.parallel(f["dir"], zdir)
                    and equal(abs(x), dims[0] / 2 - radius)
                    and equal(abs(y), dims[1] / 2 - radius)
                    and equal(lo[2], 0)
                    and equal(hi[2], height)
                    and equal(f["u"][1] - f["u"][0], math.pi / 2)
                ):
                    found.add((x > 0, y > 0))
            if "end_fillet" in ROWS[case].values():
                return found == {(False, False), (False, True)}
            return len(found) == 4

        def slot(l, w):
            x = slot_position(part, origin, axes, l, w, height)
            return x is not None and equal(x, 0)

        def rail_slot(_, w):
            candidates = [
                g["axis"]
                for g in e.cyl_groups(part, w, "int")
                if e.parallel(g["axis"].d, zdir)
            ]
            if len(candidates) != 2:
                return False
            total = abs((candidates[0].p - candidates[1].p) @ axes[0]) + w
            return 32 - e.LIN <= total <= 42 + e.LIN and slot(total, w)

        def vslot(l, w, depth, angle):
            r = w / 2
            slope = math.tan(math.radians(angle / 2))
            b = r - depth * slope
            centers = (l - w) / 2
            area = (l - w) * 2 * b + math.pi * b * b
            if not any(
                (
                    equal(f["face"].Area(), area)
                    and all(
                        (
                            equal(v, 0)
                            for v in (
                                (np.asarray(f["face"].Center().toTuple()) - origin)
                                @ axes.T
                            )[:2]
                        )
                    )
                    for f in horizontal(height - depth, 1)
                )
            ):
                return False
            rounded = set()
            for f in part.faces:
                if (
                    f["type"] != "cone"
                    or f["kind"] != "int"
                    or (not e.parallel(f["dir"], zdir))
                ):
                    continue
                x, y, z = (f["apex"] - origin) @ axes.T
                lo, hi = bounds(f)
                if (
                    equal(abs(x), centers)
                    and equal(y, 0)
                    and equal(f["semi"], angle / 2)
                    and equal(abs(height - z) * slope, r)
                    and equal(f["u"][1] - f["u"][0], math.pi)
                    and equal(lo[2], height - depth)
                    and equal(hi[2], height)
                ):
                    rounded.add(x > 0)
            if len(rounded) != 2:
                return False
            side_norm = 1 / math.sqrt(1 + slope * slope)
            return all(
                (
                    any(
                        (
                            equal(f["normal"] @ axes[1], normal * side_norm)
                            and equal(f["normal"] @ zdir, slope * side_norm)
                            and equal(bounds(f)[1][0] - bounds(f)[0][0], l - w)
                            and equal(bounds(f)[0][2], height - depth)
                            and equal(bounds(f)[1][2], height)
                            and equal(
                                abs(
                                    (f["point"] - origin) @ axes[1]
                                    - normal
                                    * slope
                                    * (height - (f["point"] - origin) @ zdir)
                                ),
                                r,
                            )
                            for f in plane
                        )
                    )
                    for normal in (-1, 1)
                )
            )

        def open_slot(reach, w, depth):
            r = w / 2
            center = dims[0] / 2 - reach + r
            for f in horizontal(height - depth, 1):
                lo, hi = bounds(f)
                if (
                    not equal(f["face"].Area(), (reach - r) * w + math.pi * r * r / 2)
                    or not equal(lo[1], -r)
                    or (not equal(hi[1], r))
                ):
                    continue
                for direction in (-1, 1):
                    if not any(
                        (equal(x, direction * dims[0] / 2) for x in (lo[0], hi[0]))
                    ):
                        continue
                    for group in e.cyl_groups(part, w, "int"):
                        axis = group["axis"]
                        x, y, _ = (axis.p - origin) @ axes.T
                        if (
                            e.parallel(axis.d, zdir)
                            and equal(x, direction * center)
                            and equal(y, 0)
                            and equal(
                                sum((q["face"].Area() for q in group["faces"])),
                                math.pi * r * depth,
                            )
                            and all(
                                (
                                    equal(bounds(q)[0][2], height - depth)
                                    and equal(bounds(q)[1][2], height)
                                    for q in group["faces"]
                                )
                            )
                        ):
                            return True
            return False

        def transverse(d, stations):
            matches = []
            for group in e.cyl_groups(part, d, "int"):
                axis = group["axis"]
                xyz = (axis.p - origin) @ axes.T
                if (
                    not e.parallel(axis.d, axes[1])
                    or not any((equal(xyz[0], x) for x in stations))
                    or (not equal(xyz[2], height / 2))
                ):
                    continue
                segments = [bounds(f) for f in group["faces"]]
                left, right = (
                    min((lo[1] for lo, _ in segments)),
                    max((hi[1] for _, hi in segments)),
                )
                if equal(left, -dims[1] / 2) and equal(right, dims[1] / 2):
                    matches.append(xyz[0])
            return len(matches) == len(stations) and all(
                (any((equal(wanted, x) for x in matches)) for wanted in stations)
            )

        def parallel_slots(l, w, y):
            c = (l - w) / 2
            r = w / 2
            caps = []
            for group in e.cyl_groups(part, w, "int"):
                axis = group["axis"]
                if (
                    e.parallel(axis.d, zdir)
                    and equal(
                        sum((g["face"].Area() for g in group["faces"])),
                        math.pi * r * height,
                    )
                    and all(
                        (
                            equal(bounds(g)[0][2], 0.0)
                            and equal(bounds(g)[1][2], height)
                            for g in group["faces"]
                        )
                    )
                ):
                    caps.append(((axis.p - origin) @ axes.T)[:2])
            expected = positions(c, y)
            if len(caps) != 4 or not all(
                (
                    any((equal(a, x) and equal(b, z) for x, z in caps))
                    for a, b in expected
                )
            ):
                return False
            for station in (-y, y):
                for s in (-1, 1):
                    border = station + s * r
                    if not any(
                        (
                            equal(f["normal"] @ axes[1], -s)
                            and equal((f["point"] - origin) @ axes[1], border)
                            and equal(bounds(f)[0][0], -c)
                            and equal(bounds(f)[1][0], c)
                            and equal(bounds(f)[0][2], 0.0)
                            and equal(bounds(f)[1][2], height)
                            for f in plane
                        )
                    ):
                        return False
                for t in (-c, 0, c):
                    if part.runs_line(
                        origin + t * axes[0] + station * axes[1],
                        zdir,
                        -0.1,
                        height + 0.1,
                    ):
                        return False
            return True

        def end_bore(d, depth):
            for group in e.cyl_groups(part, d, "int"):
                axis = group["axis"]
                _, y, z = (axis.p - origin) @ axes.T
                if (
                    not e.parallel(axis.d, axes[0])
                    or not equal(y, 0.0)
                    or (not equal(z, height / 2))
                ):
                    continue
                limits = [bounds(f) for f in group["faces"]]
                a, b = (
                    min((lo[0] for lo, _ in limits)),
                    max((hi[0] for _, hi in limits)),
                )
                if not equal(b - a, depth):
                    continue
                ends = (-1,) if case in ROUND_BAR else (-1, 1)
                for sign in ends:
                    if not equal(a if sign < 0 else b, sign * dims[0] / 2):
                        continue
                    floor = b if sign < 0 else a
                    if any(
                        (
                            equal(f["normal"] @ axes[0], sign)
                            and equal((f["point"] - origin) @ axes[0], floor)
                            and equal(f["face"].Area(), math.pi * d * d / 4)
                            and e.within(
                                (
                                    (np.asarray(f["face"].Center().toTuple()) - origin)
                                    @ axes.T
                                )[1],
                                0.0,
                            )
                            and e.within(
                                (
                                    (np.asarray(f["face"].Center().toTuple()) - origin)
                                    @ axes.T
                                )[2],
                                height / 2,
                            )
                            for f in plane
                        )
                    ):
                        return True
            return False

        def open_vee(w, depth, angle):
            slope = math.tan(math.radians(angle / 2))
            bottom = w - 2 * depth * slope
            if not any(
                (
                    equal(bounds(f)[0][0], -dims[0] / 2)
                    and equal(bounds(f)[1][0], dims[0] / 2)
                    and equal(bounds(f)[0][1], -bottom / 2)
                    and equal(bounds(f)[1][1], bottom / 2)
                    and equal(f["face"].Area(), bottom * dims[0])
                    for f in horizontal(height - depth, 1)
                )
            ):
                return False
            side = 1 / math.sqrt(1 + slope * slope)
            return all(
                (
                    any(
                        (
                            equal(f["normal"] @ axes[1], s * side)
                            and equal(f["normal"] @ zdir, slope * side)
                            and equal(bounds(f)[0][0], -dims[0] / 2)
                            and equal(bounds(f)[1][0], dims[0] / 2)
                            and equal(bounds(f)[0][2], height - depth)
                            and equal(bounds(f)[1][2], height)
                            and equal(
                                abs(
                                    (f["point"] - origin) @ axes[1]
                                    - s
                                    * slope
                                    * (height - (f["point"] - origin) @ zdir)
                                ),
                                w / 2,
                            )
                            for f in plane
                        )
                    )
                    for s in (-1, 1)
                )
            )

        def rim(size, rounded):
            if rounded:
                curves = [
                    f
                    for f in e._coaxial_faces(part, z_axis, "torus")
                    if equal(f["major"] + f["minor"], 48.0) and equal(f["minor"], size)
                ]
                return len(curves) == 1 and equal(bounds(curves[0])[1][2], height)
            candidates = []
            for f in e._coaxial_faces(part, z_axis, "cone"):
                lo, hi = bounds(f)
                z = (f["apex"] - origin) @ zdir
                if (
                    f["kind"] == "ext"
                    and equal(f["semi"], 45.0)
                    and equal(hi[2] - lo[2], size)
                    and equal(lo[2], 0.0)
                ):
                    if equal(max((abs(z - t) for t in (lo[2], hi[2]))), 48.0):
                        candidates.append(f)
            return len(candidates) == 1

        def annulus(d, w, depth):
            floor = math.pi * d * w
            return (
                any(
                    (
                        equal(f["face"].Area(), floor)
                        and len(f["face"].Wires()) == 2
                        and all(
                            (
                                equal(q, 0)
                                for q in (
                                    (np.asarray(f["face"].Center().toTuple()) - origin)
                                    @ axes.T
                                )[:2]
                            )
                        )
                        for f in horizontal(height - depth, 1)
                    )
                )
                and interior_cyl(d + w, height - depth, height)
                and any(
                    (
                        equal(bounds(f)[0][2], height - depth)
                        and equal(bounds(f)[1][2], height)
                        for f in e._coaxial_faces(part, z_axis, "cyl")
                        if f["kind"] == "ext" and equal(f["r"] * 2, d - w)
                    )
                )
            )

        def polar(d, n, pcd, head):
            xy = openings(d)
            if len(xy) != n or not all(
                (equal(math.hypot(x, y), pcd / 2) for x, y in xy)
            ):
                return False
            angles = sorted((math.atan2(y, x) % math.tau for x, y in xy))
            if not all(
                (
                    equal(math.degrees((b - a) % math.tau), 360 / n)
                    for a, b in zip(angles, angles[1:] + angles[:1])
                )
            ):
                return False
            if head is None:
                return all((interior_cyl(d, 0, height, x, y) for x, y in xy))
            dd, depth = head
            return all(
                (
                    interior_cyl(d, 0, height - depth, x, y)
                    and interior_cyl(dd, height - depth, height, x, y)
                    for x, y in xy
                )
            )

        functions = {
            "pocket": pocket,
            "step": rebate,
            "holes": lambda d, x, y: compare_holes(d, positions(x, y)),
            "bore": bore,
            "hex": hexagon,
            "slot": slot,
            "fillet": corners,
            "vslot": vslot,
            "open_slot": open_slot,
            "side_bore": lambda d, x: transverse(d, (x,)),
            "side_pair": lambda d, x: transverse(d, (-x, x)),
            "parallel_slots": parallel_slots,
            "end_bore": end_bore,
            "open_vee": open_vee,
            "rim": rim,
            "annulus": annulus,
            "polar": polar,
            "rail_slot": rail_slot,
            "rail_step": lambda w, floor: rebate(w, height - floor, 0),
        }
        outcome = [bool(blank)]
        for name in ROWS[case].values():
            detail = DETAILS[name]
            outcome.append(bool(functions[detail.operation](*detail.values)))
        return outcome

    best = [False] * len(FACTS[case])
    for x in directions:
        for sign in (1, -1):
            z = normal * sign
            axes = np.asarray((x, np.cross(z, x), z))
            trial = observe(origin + (height * normal if sign < 0 else 0), axes)
            if all(trial):
                return [lambda: True for _ in trial]
            if sum(trial) > sum(best):
                best = trial
    return [lambda ok=ok: ok for ok in best]
