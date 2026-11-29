"""Mechanical requirement checks and fixed case parameters."""

import math
import numpy as np
from .plate_designs import BOSSES, BOXES, HOLES, POCKETS, ROUND, SLOTS
from .prototype_checker import (
    axial_body,
    evaluator,
    face_bounds,
    nominal,
    rectangle_frame,
    stock,
)


def frame(part):
    e = evaluator()
    _, axes, _ = rectangle_frame(part)
    ax = e.Axis([0, 0, 0], axes[2])
    ax.u, ax.v = axes[:2]
    limits = part.frame_box(ax)
    lo, hi = (np.asarray(limits[:3]), np.asarray(limits[3:]))
    origin = axes.T @ [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]]
    return (origin, axes, hi - lo)


def straight_bores(part, diameter, origin, axes):
    e = evaluator()
    out = []
    for group in e.cyl_groups(part, diameter, "int"):
        axis = group["axis"]
        if not e.parallel(axis.d, axes[2]):
            continue
        lo, hi = part.span(axis)
        if not part.runs_line(axis.p, axis.d, lo - 0.1, hi + 0.1):
            out.append((axis.p - origin) @ axes.T)
    return sorted(((float(x), float(y)) for x, y, _ in out))


def centered_bore(part, diameter, origin, axes):
    e = evaluator()
    found = straight_bores(part, diameter, origin, axes)
    return len(found) == 1 and all((e.within(v, 0) for v in found[0]))


def find_floor(part, origin, axes, stock_top):
    e = evaluator()
    floors = [
        f
        for f in part.faces
        if f["type"] == "plane"
        and f["normal"] @ axes[2] > 0.999
        and (e.LIN < (f["point"] - origin) @ axes[2] < stock_top - e.LIN)
    ]
    if not floors:
        return None
    return max(floors, key=lambda f: f["face"].Area())


def measured_pocket(part, origin, axes, stock_top, floor, radius):
    e = evaluator()
    if floor is None:
        return None
    lo, hi = face_bounds(floor, origin, axes)
    l, w, _ = hi - lo
    walls, corners = ([], [])
    for f in part.faces:
        a, b = face_bounds(f, origin, axes)
        if not (e.within(a[2], lo[2]) and e.within(b[2], stock_top)):
            continue
        if f["type"] == "plane" and abs(f["normal"] @ axes[2]) < 0.001:
            nx, ny, _ = f["normal"] @ axes.T
            if (
                abs(nx) > 0.999
                and e.within(b[1] - a[1], w - 2 * radius)
                and any((e.within(a[0], x) for x in (lo[0], hi[0])))
                and e.within((a[1] + b[1]) / 2, (lo[1] + hi[1]) / 2)
            ):
                walls.append((0, round(a[0], 4)))
            if (
                abs(ny) > 0.999
                and e.within(b[0] - a[0], l - 2 * radius)
                and any((e.within(a[1], y) for y in (lo[1], hi[1])))
                and e.within((a[0] + b[0]) / 2, (lo[0] + hi[0]) / 2)
            ):
                walls.append((1, round(a[1], 4)))
        if (
            f["type"] == "cyl"
            and f["kind"] == "int"
            and radius
            and e.within(f["r"], radius)
        ):
            x, y, _ = (f["loc"] - origin) @ axes.T
            if any((e.within(x, v) for v in (lo[0] + radius, hi[0] - radius))) and any(
                (e.within(y, v) for v in (lo[1] + radius, hi[1] - radius))
            ):
                corners.append((round(x, 4), round(y, 4)))
    if len(set(walls)) != 4 or (radius and len(set(corners)) != 4):
        return None
    return ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, l, w, stock_top - lo[2])


def slot_position(part, origin, axes, length, width, stock_height):
    e = evaluator()
    caps = [
        g["axis"]
        for g in e.cyl_groups(part, width, "int")
        if e.parallel(g["axis"].d, axes[2])
        and sum((f["u"][1] - f["u"][0] for f in g["faces"])) < math.pi + 0.001
        and (sum((f["u"][1] - f["u"][0] for f in g["faces"])) > math.pi - 0.001)
    ]
    if len(caps) != 2:
        return None
    x0, y0, _ = (caps[0].p - origin) @ axes.T
    x1, y1, _ = (caps[1].p - origin) @ axes.T
    x, y = ((x0 + x1) / 2, (y0 + y1) / 2)
    if (
        not e.within(y, 0)
        or not e.within(y0, y1)
        or (not e.within(abs(x1 - x0) + width, length))
    ):
        return None
    za = axes[2]
    opening = origin + x * axes[0] + y * axes[1]
    if part.runs_line(opening, za, -0.1, stock_height + 0.1):
        return None
    sides = [
        f
        for f in part.faces
        if f["type"] == "plane" and abs(f["normal"] @ axes[1]) > 0.999
    ]
    if not all(
        (
            any(
                (
                    e.within((f["point"] - origin) @ axes[1], sign * width / 2)
                    and e.within(f["normal"] @ axes[1], -sign, 0.001)
                    and e.within(
                        face_bounds(f, origin, axes)[1][0]
                        - face_bounds(f, origin, axes)[0][0],
                        length - width,
                    )
                    for f in sides
                )
            )
            for sign in (-1, 1)
        )
    ):
        return None
    return x


def checks_for(task, part):
    e = evaluator()
    p = lambda pred, **kw: nominal(part, pred, **kw)
    same = lambda a, b: e.within(float(a), b)
    if task in ROUND:
        d, h = ROUND[task]
        body = lambda: axial_body(part, d, h)
        if task == "S21":
            return [
                body,
                lambda: p("polygon", axis=stock(d), n=6, s=26, between="void", height=6)
                and any(
                    (
                        p("floor", axis=stock(d), depth=6, end=end)
                        for end in ("min", "max")
                    )
                ),
                lambda: p(
                    "cyl", d=12, kind="int", axis=stock(d), through=True, count=1
                ),
            ]
        return [
            body,
            lambda: p("cyl", d=24, kind="int", axis=stock(d), through=True, count=1),
            lambda: p(
                "holes", d=6, count=6, axis=stock(d), pcd=68, equal=True, through=True
            ),
        ]
    if task not in BOXES:
        raise KeyError(task)
    origin, axes, dims = frame(part)
    l, w, h = BOXES[task]
    if task in BOSSES:
        d, rise = BOSSES[task]
        xy = all((same(a, b) for a, b in zip(dims[:2], (l, w))))
        base_top = any(
            (
                f["type"] == "plane"
                and f["normal"] @ axes[2] > 0.999
                and same((f["point"] - origin) @ axes[2], h)
                for f in part.faces
            )
        )
        boss = False
        for face in part.faces:
            if (
                face["type"] != "cyl"
                or face["kind"] != "ext"
                or (not same(2 * face["r"], d))
            ):
                continue
            axis = e.Axis(face["loc"], face["dir"])
            a, b = face_bounds(face, origin, axes)
            coords = (axis.p - origin) @ axes.T
            if (
                e.parallel(axis.d, axes[2])
                and all((same(v, 0) for v in coords[:2]))
                and same(a[2], h)
                and same(b[2], h + rise)
            ):
                boss = True
        checks = [lambda: xy and base_top, lambda: boss]
        if task == "S30":

            def floor():
                for f in part.faces:
                    if (
                        f["type"] == "plane"
                        and f["normal"] @ axes[2] > 0.999
                        and same((f["point"] - origin) @ axes[2], 14)
                        and same(f["face"].Area(), math.pi * 25)
                        and all(
                            (
                                same(t, 0)
                                for t in (
                                    (np.asarray(f["face"].Center().toTuple()) - origin)
                                    @ axes.T
                                )[:2]
                            )
                        )
                    ):
                        return any(
                            (
                                g["axis"].coaxial(origin, axes[2])
                                for g in e.cyl_groups(part, 10, "int")
                            )
                        )
                return False

            checks.append(floor)
        if task != "S28":
            return checks
    else:

        def body():
            if not all((same(a, b) for a, b in zip(dims, (l, w, h)))):
                return False
            if task == "S18":
                ends = e.cyl_groups(part, w, "ext")
                return len(ends) == 2 and all(
                    (
                        e.parallel(g["axis"].d, axes[2])
                        and same(abs(((g["axis"].p - origin) @ axes.T)[0]), (l - w) / 2)
                        and same(((g["axis"].p - origin) @ axes.T)[1], 0)
                        for g in ends
                    )
                )
            return True

        checks = [body]
    if task in SLOTS:
        length, width, x = SLOTS[task]
        slot_x = slot_position(part, origin, axes, length, width, h)
        checks.append(lambda: slot_x is not None and same(abs(slot_x), abs(x)))
    if task in POCKETS:
        length, width, depth, radius, x = POCKETS[task]
        candidate = find_floor(part, origin, axes, h)
        measured = measured_pocket(part, origin, axes, h, candidate, radius)
        if task == "S24":

            def rim():
                if not measured:
                    return False
                x, y, dx, dy, _ = measured
                rims = ((l - dx) / 2, (w - dy) / 2)
                return (
                    same(x, 0)
                    and same(y, 0)
                    and same(rims[0], rims[1])
                    and (5 - e.LIN <= rims[0] <= 7 + e.LIN)
                )

            checks += [
                rim,
                lambda: candidate is not None
                and 3 - e.LIN <= (candidate["point"] - origin) @ axes[2] <= 4 + e.LIN,
                lambda: not any(
                    (f["type"] == "cyl" and f["kind"] == "int" for f in part.faces)
                ),
            ]
            return checks
        checks.append(
            lambda: measured is not None
            and all(
                (
                    same(a, b)
                    for a, b in zip(
                        [abs(measured[0]), *measured[1:]],
                        (abs(x), 0, length, width, depth),
                    )
                )
            )
            and (task != "S19" or (slot_x is not None and slot_x * measured[0] < 0))
        )
    if task in HOLES:
        d, pattern, points = HOLES[task]
        if d:
            checks.append(lambda: centered_bore(part, d, origin, axes))
        if task == "D21":
            xy = straight_bores(part, pattern, origin, axes)
            checks += [
                lambda: len(xy) == 4
                and all((same(y, 0) for _, y in xy))
                and same((xy[0][0] + xy[-1][0]) / 2, 0)
                and (
                    max(np.diff([x for x, _ in xy])) - min(np.diff([x for x, _ in xy]))
                    <= e.LIN
                ),
                lambda: len(xy) == 4
                and all(
                    (same(dims[0] / 2 - abs(x) - 4, 10) for x, _ in (xy[0], xy[-1]))
                ),
            ]
        elif pattern:

            def correct_pattern():
                xy = straight_bores(part, pattern, origin, axes)
                return len(xy) == len(points) and all(
                    (any((same(x, a) and same(y, b) for a, b in xy)) for x, y in points)
                )

            checks.append(correct_pattern)
    return checks
