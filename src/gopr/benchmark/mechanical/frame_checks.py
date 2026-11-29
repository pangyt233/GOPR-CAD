"""Mechanical requirement checks and fixed case parameters."""

import math
import numpy as np
from .frame_designs import BORES, BOXES, FILLET, FIXINGS, POCKETS, POSTS, ROUND, SLOTS
from .plate_checks import find_floor, frame, measured_pocket, straight_bores
from .prototype_checker import evaluator, face_bounds, stock


def checks_for(task, part):
    e = evaluator()
    same = lambda a, b: e.within(float(a), b)
    if task in BOXES:
        l, w, h = BOXES[task]
        origin, axes, dims = frame(part)
    else:
        diameter, h = ROUND[task]
        axis = e.axis_of(part, stock(diameter))
        a, b = part.span(axis)
        origin, axes, dims = (
            axis.point(a),
            np.array([axis.u, axis.v, axis.d]),
            [diameter, diameter, b - a],
        )
        l, w = (diameter, diameter)

    def flip():
        return (origin + dims[2] * axes[2], axes * np.array([[1], [-1], [-1]]))

    if task == "R10":
        bores = e.cyl_groups(part, 10, "int")
        if bores:
            faces = bores[0]["faces"]
            span = [
                (np.array(v.toTuple()) - origin) @ axes[2]
                for f in faces
                for v in f["face"].Vertices()
            ]
            if span and min(span) < dims[2] - max(span):
                origin, axes = flip()
    if task == "R12":
        pockets = [
            f
            for f in part.faces
            if f["type"] == "plane"
            and abs(f["normal"] @ axis.d) > 0.999
            and (e.LIN < (f["point"] - origin) @ axes[2] < dims[2] - e.LIN)
        ]
        if pockets:
            floor = max(pockets, key=lambda f: f["face"].Area())
            if floor["normal"] @ axes[2] < 0:
                origin, axes = flip()
            lines = [
                edge for edge in floor["face"].Edges() if edge.geomType() == "LINE"
            ]
            if lines:
                x = np.array(
                    max(lines, key=lambda edge: edge.Length()).tangentAt(0.5).toTuple()
                )
                axes = np.array([x, np.cross(axes[2], x), axes[2]])
    loc = lambda p: (np.asarray(p) - origin) @ axes.T
    up = [
        f for f in part.faces if f["type"] == "plane" and f["normal"] @ axes[2] > 0.999
    ]
    down = [
        f for f in part.faces if f["type"] == "plane" and f["normal"] @ axes[2] < -0.999
    ]

    def blank():
        if not same(dims[0], l) or not same(dims[1], w):
            return False
        if task in POSTS:
            return any((same(loc(f["point"])[2], h) for f in up))
        return same(dims[2], h)

    def upright():
        d, p, top, n = POSTS[task]
        if n:
            faces = [
                f
                for f in part.faces
                if f["type"] == "plane"
                and abs(f["normal"] @ axes[2]) < 0.001
                and same((f["point"] - origin) @ f["normal"], d / 2)
                and all(
                    (
                        same(v, t)
                        for v, t in zip(
                            [arr[2] for arr in face_bounds(f, origin, axes)], (h, h + p)
                        )
                    )
                )
            ]
            angles = sorted(
                (
                    math.atan2(f["normal"] @ axes[1], f["normal"] @ axes[0])
                    % (2 * math.pi)
                    for f in faces
                )
            )
            return (
                len(angles) == n
                and any((abs(f["normal"] @ axes[1]) > 0.999 for f in faces))
                and all(
                    (
                        same(math.degrees((b - a) % (2 * math.pi)), 360 / n)
                        for a, b in zip(angles, angles[1:] + angles[:1])
                    )
                )
            )
        if top:
            return cone_shape(d, top, h, p)
        groups = e.cyl_groups(part, d, "ext")
        for g in groups:
            axis = g["axis"]
            if not e.parallel(axis.d, axes[2]) or any(
                (not same(j, 0) for j in loc(axis.p)[:2])
            ):
                continue
            spans = [face_bounds(f, origin, axes) for f in g["faces"]]
            lo, hi = (min((a[2] for a, b in spans)), max((b[2] for a, b in spans)))
            if same(lo, h) and (
                same(hi, [30, 36]) if task == "R16" else same(hi, h + p)
            ):
                return True
        return False

    def cone_shape(d, tip, z, height):
        for f in part.faces:
            if (
                f["type"] != "cone"
                or f["kind"] != "ext"
                or (not e.parallel(f["dir"], axes[2]))
            ):
                continue
            if any((not same(t, 0) for t in loc(f["loc"])[:2])):
                continue
            a, b = (p[2] for p in face_bounds(f, origin, axes))
            radii = [
                2 * abs(v - loc(f["apex"])[2]) * math.tan(math.radians(f["semi"]))
                for v in (a, b)
            ]
            if (
                same(a, z)
                and same(b, z + height)
                and same(radii[0], d)
                and same(radii[1], tip)
            ):
                return True
        return False

    def bore():
        d, depth = BORES[task]
        if depth is None:
            return any(
                (
                    same(x, 0) and same(y, 0)
                    for x, y in straight_bores(part, d, origin, axes)
                )
            )
        for g in e.cyl_groups(part, d, "int"):
            if not e.parallel(g["axis"].d, axes[2]) or any(
                (not same(v, 0) for v in loc(g["axis"].p)[:2])
            ):
                continue
            spans = [face_bounds(f, origin, axes) for f in g["faces"]]
            minimum = min((a[2] for a, b in spans))
            maximum = max((b[2] for a, b in spans))
            if not same(maximum, dims[2]):
                continue
            dep_ok = (
                maximum - minimum >= 12 - e.LIN and minimum >= h + 4 - e.LIN
                if task == "R16"
                else same(maximum - minimum, depth)
            )
            if (
                dep_ok
                and (task != "T32" or same(minimum - h, 6))
                and any(
                    (
                        same(loc(f["point"])[2], minimum)
                        and same(f["face"].Area(), math.pi * (d / 2) ** 2)
                        for f in up
                    )
                )
            ):
                return True
        return False

    def pocket():
        ll, ww, depth, r, x, inverted = POCKETS[task]
        q, arr = flip() if inverted else (origin, axes)
        surface = h
        floor = find_floor(part, q, arr, surface)
        if task == "D16":
            floor = next((f for f in up if same(loc(f["point"])[2], h - depth)), None)
        sample = measured_pocket(part, q, arr, surface, floor, r)
        if sample is None:
            return False
        xx, yy, aa, bb, dc = sample
        return all(
            (same(v, t) for v, t in zip([abs(xx), yy, aa, bb], (abs(x), 0, ll, ww)))
        ) and (task == "T34" or same(dc, depth))

    def fix():
        d, goals = FIXINGS[task]
        found = straight_bores(part, d, origin, axes)
        return len(found) == len(goals) and all(
            (any((same(x, u) and same(y, v) for u, v in found)) for x, y in goals)
        )

    def holes_at(d, r):
        groups = []
        for g in e.cyl_groups(part, d, "int"):
            q = g["axis"]
            if e.parallel(q.d, axes[2]) and same(np.linalg.norm(loc(q.p)[:2]), r):
                groups.append(g)
        return groups

    def polar_ok(d, r):
        chosen = [
            g for g in e.cyl_groups(part, d, "int") if e.parallel(g["axis"].d, axes[2])
        ]
        if len(chosen) != 4 or any(
            (not same(np.linalg.norm(loc(g["axis"].p)[:2]), r) for g in chosen)
        ):
            return False
        az = sorted(
            (math.atan2(*loc(g["axis"].p)[1::-1]) % (2 * math.pi) for g in chosen)
        )
        return all(
            (
                same(math.degrees((b - a) % (2 * math.pi)), 90)
                for a, b in zip(az, az[1:] + az[:1])
            )
        )

    def openings(count):
        return any(
            (
                same(loc(f["point"])[2], 0) and len(f["face"].innerWires()) == count
                for f in down
            )
        )

    def fillets():
        r = FILLET[task]
        groups = e.cyl_groups(part, 2 * r, "ext")
        return len(groups) == 4 and all(
            (
                e.parallel(g["axis"].d, axes[2])
                and same(abs(loc(g["axis"].p)[0]), l / 2 - r)
                and same(abs(loc(g["axis"].p)[1]), w / 2 - r)
                for g in groups
            )
        )

    def slot():
        ll, ww, xs, angle = SLOTS[task]
        caps = []
        for g in e.cyl_groups(part, ww, "int"):
            if not e.parallel(g["axis"].d, axes[2]):
                continue
            spans = [face_bounds(f, origin, axes) for f in g["faces"]]
            if same(min((a[2] for a, b in spans)), 0) and same(
                max((b[2] for a, b in spans)), h
            ):
                caps.append(loc(g["axis"].p)[:2])
        if len(caps) != 2 * len(xs):
            return None
        if task == "T24":
            v = caps[0] - caps[1]
            if same(np.linalg.norm(v), ll - ww) and all(
                (same(t, 0) for t in (caps[0] + caps[1]) / 2)
            ):
                return v / np.linalg.norm(v)
            return None
        dist = (ll - ww) / 2
        targets = [
            (x + sign * dist, 0) if angle == 0 else (x, sign * dist)
            for x in xs
            for sign in (-1, 1)
        ]
        return (
            True
            if all(
                (
                    any((all((same(a, b) for a, b in zip(vec, end))) for vec in caps))
                    for end in targets
                )
            )
            else None
        )

    def horizontal():
        for group in e.cyl_groups(part, 5, "int"):
            a = group["axis"]
            x, y, z = loc(a.p)
            if e.parallel(a.d, axes[1]) and same(x, 0) and same(z, 14):
                p = origin + 14 * axes[2]
                if sorted(
                    (part.inside(p + sign * 10 * axes[1]) for sign in (-1, 1))
                ) == [False, True]:
                    return True
        return False

    if task == "R10":
        return [blank, bore, horizontal, pocket]
    if task == "R12":

        def separation():
            groups = [
                g
                for g in e.cyl_groups(part, 8, "int")
                if e.parallel(g["axis"].d, axes[2])
            ]
            return (
                openings(4)
                and len(groups) == 4
                and all(
                    (
                        same(
                            sum((f["face"].Area() for f in group["faces"])),
                            2 * math.pi * 4 * dims[2],
                        )
                        for group in groups
                    )
                )
            )

        return [blank, lambda: polar_ok(8, [34, 36]), pocket, separation]
    if task == "R14":
        return [blank, upright, lambda: cone_shape(32, 22, 28, 14), bore]
    if task in ("R16", "T04", "T20"):
        return [blank, upright, bore, fix]
    if task == "D16":
        return [blank, upright, bore, pocket]
    if task == "T03":
        return [blank, lambda: slot() is not None and openings(2)]
    if task == "T11":
        return [
            blank,
            pocket,
            bore,
            lambda: openings(1)
            and any(
                (
                    same(loc(f["point"])[2], h) and len(f["face"].innerWires()) == 1
                    for f in up
                )
            ),
        ]
    if task == "T19":
        return [
            blank,
            lambda: slot() is not None,
            fillets,
            lambda: not any((f["type"] == "torus" for f in part.faces)),
        ]
    if task == "T24":

        def alignment():
            direction = slot()
            return (
                direction is not None
                and polar_ok(6, 35)
                and any(
                    (
                        abs(loc(g["axis"].p)[:2] @ direction) > 35 - 0.01
                        for g in holes_at(6, 35)
                    )
                )
            )

        return [blank, lambda: slot() is not None, alignment, lambda: openings(5)]
    if task == "T28":
        return [blank, pocket, fix, fillets]
    if task == "T32":
        return [blank, upright, bore]
    if task == "T34":

        def floor():
            f = find_floor(part, origin, axes, h)
            return (
                f is not None and same(loc(f["point"])[2], 6) and same(dims[2] - 6, 10)
            )

        return [blank, pocket, floor]
    raise KeyError(task)
