"""Mechanical requirement checks and fixed case parameters."""

import math
import numpy as np
from .prism_designs import BORES, PRISMS
from .prototype_checker import axis_span, evaluator


def checks_for(task, part):
    e = evaluator()
    n, across, height = PRISMS[task]
    size = [10, 14] if task == "S48" else height
    planes = [f for f in part.faces if f["type"] == "plane"]
    total_facts = 2 if task == "S48" else 4 if task in ("D13", "R06") else 3
    if not planes:
        return [lambda: False] * total_facts
    face = max(planes, key=lambda f: f["face"].Area())
    axis = e.Axis(face["face"].Center().toTuple(), face["normal"])
    ends = part.span(axis)
    same = lambda x, y: e.within(float(x), y)
    sides = [f for f in planes if abs(f["normal"] @ axis.d) < 0.001]
    external = [
        f for f in sides if same((f["point"] - axis.p) @ f["normal"], across / 2)
    ]
    directions = sorted(
        (
            math.degrees(math.atan2(f["normal"] @ axis.v, f["normal"] @ axis.u)) % 360
            for f in external
        )
    )
    body = (
        lambda: len(directions) == n
        and all(
            (
                same((directions[(k + 1) % n] - directions[k]) % 360, 360 / n)
                for k in range(n)
            )
        )
        and all((same(b - a, size) for a, b in (axis_span(axis, f) for f in external)))
    )

    def bore_ok():
        bore = BORES[task]
        groups = e.cyl_groups(part, bore, "int")
        return (
            len(groups) == 1
            and axis.coaxial(groups[0]["axis"].p, groups[0]["axis"].d)
            and (not part.runs_line(axis.p, axis.d, ends[0] - 0.1, ends[1] + 0.1))
        )

    def square():
        half = 7 if task == "S48" else 12
        walls = [
            f
            for f in sides
            if same((f["point"] - axis.p) @ f["normal"], -half)
            and same(f["face"].Area(), 14 * half)
        ]
        if len(walls) != 4:
            return False
        if not any(
            (e.parallel(f["normal"], s["normal"]) for f in walls for s in external)
        ):
            return False
        if not all(
            (
                sum((e.parallel(w["normal"], f["normal"]) for f in walls)) == 2
                for w in walls
            )
        ):
            return False
        recess_depths = [axis_span(axis, f) for f in walls]
        if not all(
            (
                same(a, recess_depths[0][0])
                and same(b, recess_depths[0][1])
                and same(b - a, 7)
                for a, b in recess_depths
            )
        ):
            return False
        return any(
            (any((same(end, station) for end in ends)) for station in recess_depths[0])
        )

    bevels = []
    if task in ("S10", "D13", "T06"):
        for f in e._coaxial_faces(part, axis, "cone"):
            a, b = axis_span(axis, f)
            if f["kind"] == "int" and same(f["semi"], 45):
                if same(a, ends[0]):
                    bevels.append((0, b - a))
                elif same(b, ends[1]):
                    bevels.append((1, b - a))
    if task == "S10":
        return [
            body,
            bore_ok,
            lambda: len(bevels) == 2
            and {i for i, _ in bevels} == {0, 1}
            and all((same(w, 0.6) for _, w in bevels)),
        ]
    if task == "T06":
        return [body, bore_ok, lambda: len(bevels) == 1 and same(bevels[0][1], 0.8)]
    if task == "R06":
        roots = [
            e._cyl_interval(axis, f)
            for f in e._coaxial_faces(part, axis, "cyl")
            if f["kind"] == "int" and same(f["r"], 14)
        ]
        positions = []
        for a, b in roots:
            center = (a + b) / 2
            if (
                same(b - a, 4)
                and any((same(abs(center - t), 7) for t in ends))
                and (not any((same(center, pos) for pos in positions)))
            ):
                positions.append(center)

        def port():
            if len(positions) != 1:
                return False
            for g in e.cyl_groups(part, 4, "int"):
                side = g["axis"]
                z = axis.t(side.p)
                if (
                    abs(side.d @ axis.d) > 0.001
                    or not same(z, positions[0])
                    or e.lines_dist(side.p, side.d, axis.p, axis.d) > e.LIN
                ):
                    continue
                pt = axis.point(z)
                if any((e.parallel(f["normal"], side.d) for f in external)) and sorted(
                    (part.inside(pt + sign * 18 * side.d) for sign in (-1, 1))
                ) == [False, True]:
                    return True
            return False

        return [body, bore_ok, lambda: len(positions) == 1, port]
    if task == "D13":
        roots = [
            e._cyl_interval(axis, f)
            for f in e._coaxial_faces(part, axis, "cyl")
            if f["kind"] == "int" and same(f["r"], 15)
        ]
        groove_positions = [
            i
            for i, t in enumerate(ends)
            for a, b in roots
            if same(b - a, 3) and same(abs((a + b) / 2 - t), 7)
        ]
        return [
            body,
            bore_ok,
            lambda: len(groove_positions) == 1,
            lambda: len(bevels) == 1
            and len(groove_positions) == 1
            and (bevels[0][0] != groove_positions[0])
            and same(bevels[0][1], 0.7),
        ]
    if task in ("D20", "S48"):
        return [body, square, bore_ok] if task == "D20" else [body, square]
    shafts = [
        e._cyl_interval(axis, f)
        for f in e._coaxial_faces(part, axis, "cyl")
        if f["kind"] == "ext" and same(f["r"], 13)
    ]
    length = 8 if task == "S45" else 30

    def extension():
        return (
            bool(shafts)
            and same(max((b for _, b in shafts)) - min((a for a, _ in shafts)), length)
            and any(
                (
                    same(end, vertex)
                    for end in ends
                    for span in shafts
                    for vertex in span
                )
            )
        )

    if task == "S45":
        return [body, extension, bore_ok]

    def stem_flats():
        if not shafts:
            return False
        a, b = (min((lo for lo, _ in shafts)), max((hi for _, hi in shafts)))
        flats = [
            f
            for f in sides
            if same((f["point"] - axis.p) @ f["normal"], 11)
            and any((e.parallel(f["normal"], s["normal"]) for s in external))
        ]
        return (
            len(flats) == 2
            and float(np.dot(flats[0]["normal"], flats[1]["normal"])) < -0.999
            and all(
                (
                    same(hi - lo, 16) and same((hi + lo) / 2, (a + b) / 2)
                    for lo, hi in (axis_span(axis, f) for f in flats)
                )
            )
        )

    return [body, extension, stem_flats]
