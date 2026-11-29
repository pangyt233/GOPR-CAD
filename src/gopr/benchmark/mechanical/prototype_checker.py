"""Mechanical requirement checks and fixed case parameters."""

from functools import lru_cache
import math
import numpy as np


def evaluator():
    from .. import dimensional

    return dimensional


def nominal(part, pred, **args):
    return evaluator().run_check(part, {"id": pred, "pred": pred, "args": args})["ok"]


def stock(diameter):
    return {"cyl": diameter, "kind": "ext"}


def axial_body(part, diameter, length):
    return nominal(part, "cyl", d=diameter, kind="ext") and nominal(
        part, "extent", axis=stock(diameter), value=length
    )


def cylindrical_faces(part, axis, kind, diameter):
    e = evaluator()
    return [
        f
        for f in e._coaxial_faces(part, axis, "cyl")
        if f["kind"] == kind and e.within(2 * f["r"], diameter)
    ]


def axis_span(axis, face):
    ts = [axis.t(v.toTuple()) for v in face["face"].Vertices()]
    return (min(ts), max(ts))


def groove_intervals(part, axis, root, width, offset):
    e = evaluator()
    ends = part.span(axis)
    for face in cylindrical_faces(part, axis, "ext", root):
        a, b = e._cyl_interval(axis, face)
        end = min(ends, key=lambda t: abs((a + b) / 2 - t))
        if e.within(b - a, width) and e.within(abs((a + b) / 2 - end), offset):
            yield end


def pointed_bore_opposite(part):
    e = evaluator()
    axis = e.axis_of(part, stock(34))
    ends = part.span(axis)
    e0, e1 = ends
    host_radius = 17
    recesses = [
        e._cyl_interval(axis, face)
        for face in e._coaxial_faces(part, axis, "cyl")
        if face["kind"] == "ext" and face["r"] < host_radius - e.LIN
    ]
    for lo, hi in recesses:
        near = min(ends, key=lambda end: abs((lo + hi) / 2 - end))
        entry, name, sign = (e1, "max", -1) if near == e0 else (e0, "min", 1)
        if not nominal(part, "end_cyl", axis=stock(34), d=10, end=name, length=16):
            continue
        for face in e._coaxial_faces(part, axis, "cone"):
            if face["kind"] != "int" or not e.within(2 * face["semi"], 118, e.ANG):
                continue
            base = min((sign * (t - entry) for t in axis_span(axis, face)))
            tip_station = sign * (axis.t(face["apex"]) - entry)
            if e.within(base, 16) and e.within(
                tip_station, 16 + 5 / math.tan(math.radians(59))
            ):
                return len(part.runs_line(axis.p, axis.d, e0 - 0.1, e1 + 0.1)) > 0
    return False


def taper(part):
    e = evaluator()
    axis = e.axis_of(part, stock(40))
    ends = part.span(axis)
    for face in e._coaxial_faces(part, axis, "cone"):
        if face["kind"] != "ext":
            continue
        lo, hi = axis_span(axis, face)
        if not e.within(hi - lo, 14):
            continue
        apex = axis.t(face["apex"])
        radii = [abs(t - apex) * math.tan(math.radians(face["semi"])) for t in (lo, hi)]
        small, large = sorted(radii)
        tip = (lo, hi)[radii.index(small)]
        shoulder = (lo, hi)[radii.index(large)]
        if not (
            e.within(2 * small, 22)
            and e.within(2 * large, 30)
            and any((e.within(tip, v) for v in ends))
        ):
            continue
        if any(
            (
                any((e.within(shoulder, t) for t in e._cyl_interval(axis, wall)))
                for wall in cylindrical_faces(part, axis, "ext", 40)
            )
        ):
            return True
    return False


def radial_port(part):
    e = evaluator()
    stock_axis = e.axis_of(part, stock(40))
    if not nominal(part, "radial_hole", axis=stock(40), d=4, count=1):
        return False
    for wall in cylindrical_faces(part, stock_axis, "ext", 40):
        lo, hi = e._cyl_interval(stock_axis, wall)
        middle = (lo + hi) / 2
        for group in e.cyl_groups(part, 4, "int"):
            axis = group["axis"]
            if not (
                abs(np.dot(axis.d, stock_axis.d)) < 0.001
                and e.lines_dist(axis.p, axis.d, stock_axis.p, stock_axis.d) <= e.LIN
                and e.within(stock_axis.t(axis.p), middle)
            ):
                continue
            cross = stock_axis.point(middle)
            occupied = [
                part.inside(cross + s * axis.d)
                for s in (-18, -13, -6.3, -5.7, 5.7, 6.3, 13, 18)
            ]
            if occupied in (
                [True, True, True, False, False, False, False, False],
                [False, False, False, False, False, True, True, True],
            ):
                return True
    return False


def wrench_flats(part):
    e = evaluator()
    axis = e.axis_of(part, stock(40))
    centre = sum(part.span(axis)) / 2
    for a, b, *_ in e._plane_pairs(part, 32, "material"):
        if any((abs(np.dot(row["normal"], axis.d)) > 0.001 for row in (a, b))):
            continue
        segments = [axis_span(axis, row) for row in (a, b)]
        if all(
            (
                e.within(hi - lo, 18) and e.within((hi + lo) / 2, centre)
                for lo, hi in segments
            )
        ):
            return True
    return False


def tapered_groove(part):
    e = evaluator()
    axis = e.axis_of(part, stock(40))
    ends = part.span(axis)
    for root in cylindrical_faces(part, axis, "ext", 35):
        lo, hi = e._cyl_interval(axis, root)
        middle = (lo + hi) / 2
        if not any((e.within(abs(middle - end), 6) for end in ends)):
            continue
        lip = [[], []]
        for face in e._coaxial_faces(part, axis, "cone"):
            if not e.within(face["semi"], 60, e.ANG):
                continue
            a, b = axis_span(axis, face)
            if e.within(b, lo):
                lip[0].append(a)
            if e.within(a, hi):
                lip[1].append(b)
        if any(
            (
                e.within(middle - a, 2.5) and e.within(b - middle, 2.5)
                for a in lip[0]
                for b in lip[1]
            )
        ):
            return True
    return False


def plain_sleeve(part):
    e = evaluator()
    axis = e.axis_of(part, stock([18, 20]))
    return all(
        (
            (
                np.linalg.norm(np.cross(f["normal"], axis.d)) < 0.001
                if f["type"] == "plane"
                else f["type"] == "cyl"
                and axis.coaxial(f["loc"], f["dir"])
                and e.within(
                    2 * f["r"], [18, 20] if f["kind"] == "ext" else [10.1, 10.3]
                )
            )
            for f in part.faces
        )
    )


def end_gland(part):
    e = evaluator()
    axis = e.axis_of(part, stock(76))
    ends = part.span(axis)
    for end, direction in ((ends[0], 1), (ends[1], -1)):
        ok = True
        for d, kind in ((44, "ext"), (52, "int")):
            required = sorted((end, end + direction * 2))
            actual = [
                e._cyl_interval(axis, f) for f in cylindrical_faces(part, axis, kind, d)
            ]
            ok &= any(
                (
                    all((e.within(a, b) for a, b in zip(pair, required)))
                    for pair in actual
                )
            )
        if not ok:
            continue
        floor = end + direction * 2
        if any(
            (
                f["type"] == "plane"
                and e.parallel(f["normal"], axis.d)
                and e.within(axis.t(f["point"]), floor)
                and e.within(f["face"].Area(), math.pi * (26**2 - 22**2), 0.4)
                for f in part.faces
            )
        ):
            return True
    return False


def rectangle_frame(part):
    """Infer one physical outside box frame from its bottom, without world pose."""
    e = evaluator()
    planes = [f for f in part.faces if f["type"] == "plane"]
    if not planes:
        raise e.CheckError("No planar stock surfaces")
    bottom = max(planes, key=lambda f: f["face"].Area())
    lines = [edge for edge in bottom["face"].Edges() if edge.geomType() == "LINE"]
    if not lines:
        raise e.CheckError("No straight outside edge on stock face")
    x = np.asarray(max(lines, key=lambda a: a.Length()).tangentAt(0.5).toTuple())
    z = -bottom["normal"]
    y = np.cross(z, x)
    axes = np.array([x, y, z])
    verts = np.array([v.toTuple() for v in part.shape.Vertices()]) @ axes.T
    lo, hi = (verts.min(axis=0), verts.max(axis=0))
    origin = axes.T @ [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]
    return (origin, axes, hi - lo)


def face_bounds(face, origin, axes):
    verts = (np.array([v.toTuple() for v in face["face"].Vertices()]) - origin) @ axes.T
    return (verts.min(axis=0), verts.max(axis=0))


def bracket_facts(part):
    e = evaluator()
    origin, axes, dims = rectangle_frame(part)
    horizontal = [
        f
        for f in part.faces
        if f["type"] == "plane" and e.parallel(f["normal"], axes[2])
    ]
    at8 = any((e.within((f["point"] - origin) @ axes[2], 8) for f in horizontal))
    base = e.within(dims[0], 60) and e.within(dims[1], 40) and at8
    upright = False
    for f in horizontal:
        lo, hi = face_bounds(f, origin, axes)
        if (
            e.within(hi[2], 38)
            and e.within(hi[1] - lo[1], 40)
            and e.within(hi[0] - lo[0], 8)
            and e.within(max(abs(hi[0]), abs(lo[0])), 30)
        ):
            upright = True
    rib = False
    for f in part.faces:
        if f["type"] != "plane" or abs(np.dot(f["normal"], axes[1])) > 0.001:
            continue
        lo, hi = face_bounds(f, origin, axes)
        if (
            all((e.within(float(a), b) for a, b in zip(hi - lo, (22, 6, 24))))
            and e.within((hi[1] + lo[1]) / 2, 0)
            and e.within(lo[2], 8)
            and e.within(max(abs(lo[0]), abs(hi[0])), 22)
        ):
            rib = True
    return [base, upright, rib]


def housing_facts(part):
    e = evaluator()
    origin, axes, dims = rectangle_frame(part)
    ok = lambda a, b: e.within(float(a), b)
    body = all((ok(a, b) for a, b in zip(dims, (66, 46, 20))))
    bounds = np.array([17, 11, 12])
    floor = False
    for f in part.faces:
        if f["type"] != "plane" or f["normal"] @ axes[2] < 0.999:
            continue
        lo, hi = face_bounds(f, origin, axes)
        if all((ok(a, b) for a, b in zip(lo, [-17, -11, 12]))) and all(
            (ok(a, b) for a, b in zip(hi, bounds))
        ):
            floor = True
    corners = []
    for f in part.faces:
        if f["type"] != "cyl" or f["kind"] != "int" or (not ok(f["r"], 2)):
            continue
        axis = e.Axis(f["loc"], axes[2])
        coords = (axis.p - origin) @ axes.T
        lo, hi = face_bounds(f, origin, axes)
        if (
            ok(abs(coords[0]), 15)
            and ok(abs(coords[1]), 9)
            and ok(lo[2], 12)
            and ok(hi[2], 20)
        ):
            corners.append((round(coords[0], 4), round(coords[1], 4)))
    checks = []
    for g in e.cyl_groups(part, 5, "int"):
        axis = g["axis"]
        if not e.parallel(axis.d, axes[2]):
            continue
        xv, yv, _ = (axis.p - origin) @ axes.T
        lo, hi = part.span(axis)
        if (
            not ok(abs(xv), 26)
            or not ok(yv, 0)
            or part.runs_line(axis.p, axis.d, lo - 0.1, hi + 0.1)
        ):
            continue
        if any(
            (
                ok(face_bounds(f, origin, axes)[0][2], 18)
                and ok(face_bounds(f, origin, axes)[1][2], 20)
                for f in cylindrical_faces(part, axis, "int", 9)
            )
        ):
            checks.append(xv)
    return [
        body,
        floor and len(set(corners)) == 4,
        len(checks) == 2 and checks[0] * checks[1] < 0,
    ]


def bend_facts(part):
    e = evaluator()
    tubes = [f for f in part.faces if f["type"] == "torus"]
    lines = [f for f in part.faces if f["type"] == "cyl" and f["kind"] == "ext"]
    lengths = []
    for line in lines:
        axis = e.Axis(line["loc"], line["dir"])
        a, b = e._cyl_interval(axis, line)
        lengths.append(b - a)
    uniform_d = (
        bool(lines and tubes)
        and all((e.within(2 * f["r"], 8) for f in lines))
        and all((e.within(2 * f["minor"], 8) for f in tubes))
    )
    straight = len(lengths) == 2 and all(
        (e.within(a, b) for a, b in zip(sorted(lengths), (25, 40)))
    )
    bend = False
    if len(tubes) == 1 and len(lines) == 2:
        f = tubes[0]
        sweep = (f["u"][1] - f["u"][0]) * 180 / math.pi
        distances = [e.line_dist(row["loc"], row["dir"], f["loc"]) for row in lines]
        bend = (
            e.within(f["major"], 14)
            and e.within(sweep, 90, e.ANG)
            and all((e.within(d, f["major"]) for d in distances))
            and all(
                (
                    abs(np.dot(row["dir"], f["dir"])) < 0.001
                    and e.within((row["loc"] - f["loc"]) @ f["dir"], 0)
                    for row in lines
                )
            )
        )
    return [uniform_d, straight, bend]


def round_rod_facts(part):
    e = evaluator()
    tubes = [f for f in part.faces if f["type"] == "torus"]
    if not tubes:
        return [False] * 3
    tor = max(tubes, key=lambda f: f["face"].Area())
    angle = sum((f["u"][1] - f["u"][0] for f in tubes))
    return [
        e.within(2 * tor["minor"], 5),
        e.within(2 * (tor["major"] + tor["minor"]), 65),
        abs(angle - 2 * math.pi) < 1e-05 and len(tubes) == len(part.faces),
    ]


def spline_slots(part):
    e = evaluator()
    axis = e.axis_of(part, stock(46))
    ends = part.span(axis)
    roots = cylindrical_faces(part, axis, "int", 30)
    if not roots:
        return False
    spans = [e._cyl_interval(axis, f) for f in roots]
    if not any(
        (
            all(
                (
                    e.within(min(abs(a - end), abs(b - end)), 0) and e.within(b - a, 12)
                    for a, b in spans
                )
            )
            for end in ends
        )
    ):
        return False
    plane_pairs = e._plane_pairs(part, 3, "void")
    station = sum(spans[0]) / 2
    solid_sections = sorted(part.runs_circle(axis, station, 13.5))
    if len(solid_sections) != 6 or len(plane_pairs) < 6:
        return False
    centres = []
    for (_, t), (n, _) in zip(solid_sections, solid_sections[1:] + solid_sections[:1]):
        opening = (n - t) % (2 * math.pi)
        centre = (t + opening / 2) % (2 * math.pi)
        if not e.within(2 * 13.5 * math.sin(opening / 2), 3):
            return False
        if part.inside(axis.point(station, 15 - e.LIN * 2, centre)):
            return False
        if not part.inside(axis.point(station, 15 + e.LIN * 2, centre)):
            return False
        centres.append(centre)
    centres.sort()
    return all(
        (
            e.within(math.degrees((b - a) % (2 * math.pi)), 60, e.ANG)
            for a, b in zip(centres, centres[1:] + centres[:1])
        )
    )


def physical_thread(part, diameter=16, pitch=2, length=12):
    """Use the physical pitch/phase criterion and measure length on the root."""
    e = evaluator()
    axis = e.axis_of(part, stock(diameter))
    minor_diameter = diameter - 5 * math.sqrt(3) * pitch / 8
    roots = cylindrical_faces(part, axis, "ext", minor_diameter)
    if not roots:
        return False
    spans = [e._cyl_interval(axis, face) for face in roots]
    lo, hi = (min((a for a, _ in spans)), max((b for _, b in spans)))
    if not e.within(hi - lo, length) or not any(
        (e.within(a, b) for a, b in zip((lo, hi), part.span(axis)))
    ):
        return False

    def crests(radius, angle, width):
        start, end = (lo + 0.05, hi - 0.05)
        intervals = part.runs_line(axis.point(0, radius, angle), axis.d, start, end)
        return [
            (a + b) / 2
            for a, b in intervals
            if a > start + 1e-05 and b < end - 1e-05 and e.within(b - a, width, 0.06)
        ]

    radius = (diameter - 0.649519 * pitch) / 2
    first, second = (
        crests(radius, 0, pitch / 2),
        crests(radius, math.pi / 2, pitch / 2),
    )
    if (
        len(first) < 4
        or len(second) < 4
        or (not all((e.within(d, pitch, 0.01) for d in np.diff(first))))
    ):
        return False
    centre = first[len(first) // 2]
    nearest = min(second, key=lambda t: abs(t - centre))
    if not e.within((nearest - centre) / pitch % 1.0, 0.25, 0.08):
        return False
    for radial in (radius + 0.18, diameter / 2 - 0.04):
        expected_width = pitch / 8 + 2 * (diameter / 2 - radial) / math.sqrt(3)
        if len(crests(radial, 0, expected_width)) < 4:
            return False
    return True


def other_end_plain(part):
    e = evaluator()
    axis = e.axis_of(part, stock(16))
    lo, hi = part.span(axis)
    for begin, finish in ((lo + 0.05, lo + 23.95), (hi - 23.95, hi - 0.05)):
        if all(
            (
                any(
                    (
                        e.within(a, begin) and e.within(b, finish)
                        for a, b in part.runs_line(
                            axis.point(0, 7.95, t), axis.d, begin, finish
                        )
                    )
                )
                for t in (0, 2 * math.pi / 3, 4 * math.pi / 3)
            )
        ):
            return True
    return False


def truth_checks(task, part):
    e = evaluator()
    p = lambda pred, **kw: nominal(part, pred, **kw)
    round_body = lambda d, h: axial_body(part, d, h)
    bore = lambda d, host: p(
        "cyl", d=d, kind="int", axis=stock(host), through=True, count=1
    )
    mapping = {
        "S01": [
            lambda: p("cyl", d=16, kind="ext"),
            lambda: p("extent", axis=stock(16), value=48),
            lambda: p(
                "chamfer", axis=stock(16), size=0.8, count=2, ends="both", kind="ext"
            ),
        ],
        "S03": [
            lambda: round_body(34, 54),
            lambda: next(
                groove_intervals(part, e.axis_of(part, stock(34)), 30, 4, 12), None
            )
            is not None,
            lambda: pointed_bore_opposite(part),
        ],
        "S05": [
            lambda: p("cyl", d=40, kind="ext", length=24),
            lambda: taper(part),
            lambda: bore(12, 40),
            lambda: radial_port(part),
        ],
        "S07": [
            lambda: round_body(40, 50),
            lambda: wrench_flats(part),
            lambda: tapered_groove(part),
        ],
        "S08": [
            lambda: round_body([18, 20], 26),
            lambda: bore([10.1, 10.3], [18, 20]),
            lambda: plain_sleeve(part),
        ],
        "S12": [
            lambda: round_body(76, 12),
            lambda: bore(34, 76),
            lambda: end_gland(part),
            lambda: p(
                "holes", d=5, count=4, axis=stock(76), pcd=64, equal=True, through=True
            ),
        ],
        "S41": [
            lambda: round_body(16, 36),
            lambda: physical_thread(part),
            lambda: other_end_plain(part),
        ],
        "S44": [
            lambda: round_body(46, 26),
            lambda: bore(24, 46),
            lambda: spline_slots(part),
        ],
    }
    if task in mapping:
        return mapping[task]
    aggregates = {
        "S25": bracket_facts,
        "S29": housing_facts,
        "S33": bend_facts,
        "S38": round_rod_facts,
    }
    if task not in aggregates:
        from .plate_designs import IDS as PLATE_IDS
        from .rod_designs import IDS as ROD_IDS
        from .opening_designs import IDS as OPENING_IDS
        from .cap_designs import IDS as CAP_IDS
        from .prism_designs import IDS as PRISM_IDS
        from .bracket_designs import IDS as BRACKET_IDS
        from .drive_designs import IDS as DRIVE_IDS
        from .sleeve_designs import IDS as SLEEVE_IDS
        from .turned_designs import IDS as TURNED_IDS
        from .frame_designs import IDS as FRAME_IDS
        from .thread_designs import IDS as THREAD_IDS
        from .lathe_designs import IDS as LATHE_IDS

        if task in PLATE_IDS:
            from .plate_checks import checks_for

            return checks_for(task, part)
        if task in ROD_IDS:
            from .rod_checks import checks_for

            return checks_for(task, part)
        if task in OPENING_IDS:
            from .opening_checks import checks_for

            return checks_for(task, part)
        if task in CAP_IDS:
            from .cap_checks import checks_for

            return checks_for(task, part)
        if task in PRISM_IDS:
            from .prism_checks import checks_for

            return checks_for(task, part)
        if task in BRACKET_IDS:
            from .bracket_checks import checks_for

            return checks_for(task, part)
        if task in DRIVE_IDS:
            from .drive_checks import checks_for

            return checks_for(task, part)
        if task in SLEEVE_IDS:
            from .sleeve_checks import checks_for

            return checks_for(task, part)
        if task in TURNED_IDS:
            from .turned_checks import checks_for

            return checks_for(task, part)
        if task in FRAME_IDS:
            from .frame_checks import checks_for

            return checks_for(task, part)
        if task in THREAD_IDS:
            from .thread_checks import checks_for

            return checks_for(task, part)
        if task in LATHE_IDS:
            from .lathe_checks import checks_for

            return checks_for(task, part)
        from .axial_checks import checks_for

        return checks_for(task, part)
    aggregate = lru_cache(maxsize=1)(lambda: aggregates[task](part))
    return [lambda i=i: aggregate()[i] for i in range(3)]


def scored_requirements(task, authored):
    from .cap_designs import CONNECTED_BY_VALIDITY

    overlap = (
        "C02"
        if task == "S38"
        else (
            "C03"
            if task == "T36"
            else "C04" if task == "T12" else CONNECTED_BY_VALIDITY.get(task)
        )
    )
    return [fact for fact in authored if fact["check_id"] != f"{task}.{overlap}"]
