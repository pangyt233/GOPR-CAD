"""Mechanical requirement checks and fixed case parameters."""

import math
import numpy as np
from .axial_designs import CONE, FLATS, SLEEVES, STEP
from .prototype_checker import (
    axial_body,
    axis_span,
    cylindrical_faces,
    evaluator,
    nominal,
    stock,
)


def plain_axial_wall(part, diameter, bore):
    e = evaluator()
    axis = e.axis_of(part, stock(diameter))
    return all(
        (
            (
                e.parallel(f["normal"], axis.d)
                if f["type"] == "plane"
                else f["type"] == "cyl"
                and axis.coaxial(f["loc"], f["dir"])
                and e.within(f["r"] * 2, diameter if f["kind"] == "ext" else bore)
            )
            for f in part.faces
        )
    )


def radial_groups(part, axis, diameter):
    e = evaluator()
    return [
        g
        for g in e.cyl_groups(part, diameter, "int")
        if abs(np.dot(g["axis"].d, axis.d)) < 0.001
        and e.lines_dist(g["axis"].p, g["axis"].d, axis.p, axis.d) <= e.LIN
    ]


def blind_side_port(part, diameter, bore, offset):
    e = evaluator()
    axis = e.axis_of(part, stock(diameter))
    groups = radial_groups(part, axis, 4)
    if len(groups) != 1:
        return False
    radial = groups[0]["axis"]
    centre = axis.t(radial.p)
    ends = part.span(axis)
    if not any((e.within(abs(end - centre), offset) for end in ends)):
        return False
    origin = axis.point(centre)
    s = (bore / 2 + 0.2, (diameter + bore) / 4, diameter / 2 - 0.4)
    occupied = [
        [part.inside(origin + sign * r * radial.d) for r in s] for sign in (-1, 1)
    ]
    opened, intact = sorted(occupied)
    return not any(opened) and all(intact[:2])


def opposite_flat(part, diameter):
    e = evaluator()
    axis = e.axis_of(part, stock(diameter))
    port = radial_groups(part, axis, 4)
    if len(port) != 1:
        return False
    radial = port[0]["axis"]
    centre = axis.point(axis.t(radial.p))
    points = [axis0["point"] for axis0 in port[0]["faces"]]
    side = np.sign(sum((np.dot(p - centre, radial.d) for p in points)))
    for f in part.faces:
        if f["type"] != "plane" or not e.parallel(f["normal"], radial.d):
            continue
        offset = np.dot(f["point"] - centre, radial.d)
        lo, hi = axis_span(axis, f)
        if (
            e.within(offset, -side * (diameter / 2 - 2))
            and e.within(hi - lo, 12)
            and e.within((hi + lo) / 2, sum(part.span(axis)) / 2)
        ):
            return True
    return False


def end_chamfers(part, diameter, size, count):
    e = evaluator()
    axis = e.axis_of(part, stock(diameter))
    ends = part.span(axis)
    found = set()
    for f in e._coaxial_faces(part, axis, "cone"):
        if f["kind"] != "int" or not e.within(f["semi"], 45, 0.5):
            continue
        a, b = axis_span(axis, f)
        for i, end in enumerate(ends):
            if e.within(min(abs(a - end), abs(b - end)), 0):
                found.add((i, e.within(f["span"] / math.sqrt(2), size)))
    return len(found) == count and all((ok for _, ok in found))


def cone_dims(part, stock_d, base, tip, length, *, connected=False):
    e = evaluator()
    axis = e.axis_of(part, stock(stock_d)) if connected else None
    for f in part.faces:
        if f["type"] != "cone" or f["kind"] != "ext":
            continue
        local = e.Axis(f["loc"], f["dir"])
        lo, hi = axis_span(local, f)
        k = math.tan(math.radians(f["semi"])) * 2
        ends = sorted((abs(t - local.t(f["apex"])) * k for t in (lo, hi)))
        if not (
            e.within(hi - lo, length)
            and all((e.within(a, b) for a, b in zip(ends, sorted((base, tip)))))
        ):
            continue
        if not connected:
            return True
        if not axis.coaxial(local.p, local.d):
            continue
        span = axis_span(axis, f)
        diam = [abs(t - axis.t(f["apex"])) * k for t in span]
        join = span[min(range(2), key=lambda i: abs(diam[i] - base))]
        exterior = span[1] if join == span[0] else span[0]
        if any((e.within(exterior, edge) for edge in part.span(axis))) and any(
            (
                any((e.within(join, limit) for limit in e._cyl_interval(axis, row)))
                for row in cylindrical_faces(part, axis, "ext", stock_d)
            )
        ):
            return True
    return False


def joined_cylinders(part, base, upper, length):
    e = evaluator()
    axis = e.axis_of(part, stock(base))
    for f in cylindrical_faces(part, axis, "ext", upper):
        lo, hi = e._cyl_interval(axis, f)
        if not e.within(hi - lo, length):
            continue
        for g in cylindrical_faces(part, axis, "ext", base):
            a, b = e._cyl_interval(axis, g)
            if e.within(b, lo) or e.within(a, hi):
                return True
    return False


def flats(part, diameter, depth, band):
    e = evaluator()
    axis = e.axis_of(part, stock(diameter))
    centre = sum(part.span(axis)) / 2
    for a, b, *_ in e._plane_pairs(part, diameter - 2 * depth, "material"):
        measures = [axis_span(axis, f) for f in (a, b)]
        if all(
            (
                abs(f["normal"] @ axis.d) < 0.001
                and e.within(
                    abs((f["point"] - axis.p) @ f["normal"]), diameter / 2 - depth
                )
                for f in (a, b)
            )
        ) and all(
            (
                e.within(hi - lo, band) and e.within((lo + hi) / 2, centre)
                for lo, hi in measures
            )
        ):
            return True
    return False


def blind_bore(part, host, d, depth, ends=("min", "max")):
    e = evaluator()
    axis = e.axis_of(part, stock(host))
    if nominal(part, "cyl", d=d, kind="int", axis=stock(host), through=True):
        return False
    for end in ends:
        entry = e.end_of(part, axis, end)
        start = part.span(axis)[0]
        floor = entry + (depth if e.within(entry, start) else -depth)
        if not nominal(part, "end_cyl", d=d, axis=stock(host), end=end, length=depth):
            continue
        if any(
            (
                f["type"] == "plane"
                and e.parallel(f["normal"], axis.d)
                and e.within(axis.t(f["point"]), floor)
                and e.within(f["face"].Area(), math.pi * (d / 2) ** 2, 0.12)
                for f in part.faces
            )
        ):
            return True
    return False


def checks_for(task, part):
    e = evaluator()
    p = lambda pred, **kw: nominal(part, pred, **kw)
    extent = lambda host, h: p("extent", axis=stock(host), value=h)
    cylinder = lambda d, l: p("cyl", d=d, kind="ext", count=1, length=l)
    bore = lambda d, host: p(
        "cyl", d=d, kind="int", axis=stock(host), through=True, count=1
    )
    if task in SLEEVES:
        d, h, inner = SLEEVES[task]
        if task == "S16":
            a = next(
                (f for f in part.faces if f["type"] == "cyl" and f["kind"] == "ext"),
                None,
            )
            b = next(
                (f for f in part.faces if f["type"] == "cyl" and f["kind"] == "int"),
                None,
            )
            outer_d, bore_d = (2 * a["r"] if a else 0, 2 * b["r"] if b else 0)
            return [
                lambda: 0 < outer_d <= 34 + 1e-09 and extent(outer_d, 28),
                lambda: bool(b and a) and bore([22.1, 22.3], outer_d),
                lambda: bool(b and a) and (outer_d - bore_d) / 2 >= 4 - e.LIN,
                lambda: bool(b and a) and plain_axial_wall(part, outer_d, bore_d),
            ]
        checks = [lambda: axial_body(part, d, h), lambda: bore(inner, d)]
        if task == "S09":
            checks.append(lambda: plain_axial_wall(part, d, inner))
        if task in ("S11", "D11"):
            width, depth, distance = (3, 1.5, 5) if task == "S11" else (4, 1, 6)
            checks.append(
                lambda: any(
                    (
                        p(
                            "groove",
                            axis=stock(d),
                            width=width,
                            d=inner + 2 * depth,
                            kind="int",
                            station=distance,
                            end=end,
                        )
                        for end in ("min", "max")
                    )
                )
            )
        if task in ("S14", "D02"):
            checks.append(
                lambda: end_chamfers(
                    part, d, 1 if task == "S14" else 0.5, 2 if task == "S14" else 1
                )
            )
        if task in ("S13", "D22"):
            checks.append(
                lambda: blind_side_port(part, d, inner, h / 2 if task == "S13" else 12)
            )
        if task == "S13":
            checks.append(lambda: opposite_flat(part, d))
        if task == "D07":
            checks.append(
                lambda: p(
                    "holes",
                    d=5,
                    count=5,
                    axis=stock(d),
                    pcd=56,
                    equal=True,
                    through=True,
                )
            )
        return checks
    if task in CONE:
        d, h, b, t, l = CONE[task]
        return [
            lambda: cylinder(d, h),
            lambda: cone_dims(part, d, b, t, l),
            lambda: cone_dims(part, d, b, t, l, connected=True)
            and (task != "D01" or extent(d, 44)),
        ]
    if task in STEP:
        base, h, d, length = STEP[task]
        near_small = ({"near": stock(d)},)
        return [
            lambda: cylinder(base, h),
            lambda: joined_cylinders(part, base, d, length),
            (
                (lambda: bore(18.2, base))
                if task == "S15"
                else lambda: blind_bore(part, base, 9, 19, near_small)
            ),
        ]
    if task in FLATS:
        d, h, depth, band, width, blind = FLATS[task]
        return [
            lambda: axial_body(part, d, h),
            lambda: flats(part, d, depth, band),
            lambda: blind_bore(part, d, width, blind),
        ]
    if task == "D23":
        faces = [f for f in part.faces if f["type"] == "torus"]
        if not faces:
            return [lambda: False] * 4
        t = max(faces, key=lambda f: f["face"].Area())
        return [
            lambda: e.within(2 * t["minor"], 6),
            lambda: abs(sum((f["u"][1] - f["u"][0] for f in faces)) - 2 * math.pi)
            < 1e-05
            and len(faces) == len(part.faces),
            lambda: 2 * (t["major"] + t["minor"]) <= 80 + e.LIN,
            lambda: 2 * (t["major"] - t["minor"]) >= 64 - e.LIN,
        ]
    if task == "D24":

        def groove_location():
            axis = e.axis_of(part, stock(38))
            return any(
                (
                    e.within(hi - lo, 4)
                    and any(
                        (
                            e.within(abs((lo + hi) / 2 - end), 12)
                            for end in part.span(axis)
                        )
                    )
                    for f in e._coaxial_faces(part, axis, "cyl")
                    if f["kind"] == "ext" and f["r"] < 19 - e.LIN
                    for lo, hi in (e._cyl_interval(axis, f),)
                )
            )

        return [
            lambda: axial_body(part, 38, 56)
            and (
                not any((f["type"] == "cyl" and f["kind"] == "int" for f in part.faces))
            ),
            groove_location,
            lambda: p("cyl", d=28.5, axis=stock(38), kind="ext"),
        ]
    raise KeyError(task)
