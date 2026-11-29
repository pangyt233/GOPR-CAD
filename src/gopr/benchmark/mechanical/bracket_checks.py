"""Mechanical requirement checks and fixed case parameters."""

import numpy as np
from .bracket_designs import BOXES, REBATES, RIBS, WALLS
from .plate_checks import find_floor, frame, measured_pocket, straight_bores
from .prototype_checker import evaluator, face_bounds


def checks_for(task, part):
    e = evaluator()
    origin, axes, dims = frame(part)
    length, width, height = BOXES[task]
    same = lambda v, target: e.within(float(v), target)
    local = lambda point: (point - origin) @ axes.T
    bounds = lambda row: face_bounds(row, origin, axes)
    planes = [row for row in part.faces if row["type"] == "plane"]
    upward = [row for row in planes if row["normal"] @ axes[2] > 0.999]
    x_extent = dims[0] / 2
    rectangle = (
        lambda: same(dims[0], length) and same(dims[1], width) and same(dims[2], height)
    )
    radius = REBATES[task][2] if task in REBATES else 2

    def rounds():
        return [
            f
            for f in part.faces
            if f["type"] == "cyl"
            and f["kind"] == "ext"
            and e.parallel(f["dir"], axes[2])
            and same(f["r"], radius)
        ]

    def corners():
        return {
            (round(local(row["loc"])[0], 4), round(local(row["loc"])[1], 4))
            for row in rounds()
            if same(abs(local(row["loc"])[0]), x_extent - radius)
            and same(abs(local(row["loc"])[1]), dims[1] / 2 - radius)
            and same(bounds(row)[0][2], 0)
            and same(bounds(row)[1][2], height)
        }

    if task in REBATES:
        rebate, depth, _ = REBATES[task]
        floors = []
        for f in upward:
            a, b = bounds(f)
            if (
                same(b[0] - a[0], dims[0])
                and same(b[1] - a[1], rebate)
                and (local(f["point"])[2] < height - e.LIN)
                and any((same(abs(point), dims[1] / 2) for point in (a[1], b[1])))
            ):
                floors.append((np.sign((a[1] + b[1]) / 2), a[2]))
        return [
            rectangle,
            lambda: len(floors) == 1 and same(floors[0][1], height - depth),
            lambda: len(floors) == 1
            and len(corners()) == 2
            and all((y * floors[0][0] < 0 for _, y in corners())),
        ]
    if task == "S32":

        def pocket():
            floor = find_floor(part, origin, axes, height)
            measured = measured_pocket(part, origin, axes, height, floor, 0)
            return measured is not None and all(
                (
                    same(meas, want)
                    for meas, want in zip(measured, (0, 0, 40, 24, [8, 11]))
                )
            )

        def closed():
            exterior_faces = [
                f
                for f in planes
                if f["normal"] @ axes[2] < -0.999
                or (
                    abs(f["normal"] @ axes[2]) < 0.001
                    and (
                        same(abs(local(f["point"])[0]), x_extent)
                        or same(abs(local(f["point"])[1]), dims[1] / 2)
                    )
                )
            ]
            return len(exterior_faces) == 5 and all(
                (len(f["face"].Wires()) == 1 for f in exterior_faces)
            )

        return [rectangle, pocket, closed, lambda: len(corners()) == 4]
    thickness, rise = WALLS[task]
    outer_walls = []
    for f in planes:
        a, b = bounds(f)
        sign = np.sign(f["normal"] @ axes[0])
        if (
            abs(f["normal"] @ axes[0]) > 0.999
            and same(local(f["point"])[0], sign * x_extent)
            and same(b[1] - a[1], dims[1])
            and (b[2] > height + e.LIN)
        ):
            outer_walls.append((sign, b[2]))
    wall = outer_walls[0] if len(outer_walls) == 1 else None
    orientation, top = wall if wall else (0, 0)
    inside_edge = orientation * (x_extent - thickness)

    def correct_base():
        return (
            same(dims[0], length)
            and same(dims[1], width)
            and any((same(local(row["point"])[2], height) for row in upward))
        )

    def correct_wall():
        patches = [
            bounds(f)
            for f in planes
            if same(local(f["point"])[0], inside_edge)
            and f["normal"] @ axes[0] * orientation < -0.999
            and same(bounds(f)[1][2], top)
        ]
        return (
            bool(wall and patches)
            and same(top - height, rise)
            and same(
                max((hi[1] for lo, hi in patches)) - min((lo[1] for lo, hi in patches)),
                dims[1],
            )
        )

    if task in ("S27", "R13"):

        def wall_hole():
            for group in e.cyl_groups(part, 14, "int"):
                axis = group["axis"]
                _, y, z = local(axis.p)
                if not (
                    e.parallel(axis.d, axes[0])
                    and same(y, 0)
                    and same(z, height + (top - height) / 2)
                ):
                    continue
                if task == "R13":
                    return not part.runs_line(
                        origin + z * axes[2], axes[0], -x_extent - 0.1, x_extent + 0.1
                    )
                mouth = orientation * x_extent
                cones = [
                    f
                    for f in e._coaxial_faces(part, axis, "cone")
                    if f["kind"] == "int" and same(f["semi"], 45)
                ]
                for f in cones:
                    a, b = bounds(f)
                    if same(b[0] - a[0], 3) and any(
                        (same(t, mouth) for t in (a[0], b[0]))
                    ):
                        return not part.runs_line(
                            origin + z * axes[2],
                            axes[0],
                            -x_extent - 0.1,
                            x_extent + 0.1,
                        )
            return False

        def fixings():
            d, station, offset = (6, 14, 12) if task == "S27" else (8, 15, 13)
            holes = straight_bores(part, d, origin, axes)
            return len(holes) == 2 and all(
                (
                    same(x, -orientation * (x_extent - station)) and same(y, t)
                    for (x, y), t in zip(
                        sorted(holes, key=lambda p: p[1]), (-offset, offset)
                    )
                )
            )

        if task == "S27":
            return [correct_base, correct_wall, wall_hole, fixings]
    sides = []
    for f in planes:
        if abs(f["normal"] @ axes[1]) < 0.999:
            continue
        vertices = [local(np.array(v.toTuple())) for v in f["face"].Vertices()]
        if len(vertices) != 3:
            continue
        a, b = (np.min(vertices, axis=0), np.max(vertices, axis=0))
        if (
            same(a[2], height)
            and any((same(t, inside_edge) for t in (a[0], b[0])))
            and all(
                (
                    v[0] * orientation <= inside_edge * orientation + e.LIN
                    for v in vertices
                )
            )
            and (sum((same(v[2], height) for v in vertices)) == 2)
        ):
            sides.append((a[1], b[0] - a[0], b[2] - a[2]))
    ys = sorted((y for y, _, _ in sides))
    run, rib_rise, thick, offsets = RIBS[task]

    def ribs():
        return (
            len(ys) == 2 * len(offsets)
            and all((same(b - a, thick) for a, b in zip(ys[::2], ys[1::2])))
            and all((same(x, run) and same(z, rib_rise) for _, x, z in sides))
        )

    def layout():
        pos = sorted((abs((a + b) / 2) for a, b in zip(ys[::2], ys[1::2])))
        return (
            len(pos) == len(offsets)
            and all((same(a, b) for a, b in zip(pos, sorted(map(abs, offsets)))))
            and (len(pos) == 1 or same(sum(ys), 0))
        )

    combined = lambda: ribs() and layout()
    if task == "R13":
        return [correct_base, correct_wall, combined, fixings, wall_hole]
    if task == "T25":

        def pocket():
            candidates = [f for f in upward if same(local(f["point"])[2], height - 3)]
            for f in candidates:
                area = measured_pocket(part, origin, axes, height, f, 0)
                if area and all(
                    (
                        same(a, b)
                        for a, b in zip(
                            area, (-orientation * (x_extent - 18), 0, 18, 12, 3)
                        )
                    )
                ):
                    return True
            return False

        return [correct_base, correct_wall, combined, pocket]
    if task in ("D08", "T12"):
        return [correct_base, correct_wall, combined]
    return [correct_base, correct_wall, ribs, layout]
