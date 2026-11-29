"""Mechanical requirement checks and fixed case parameters."""

FACTS = {case: ("G01", "G02") for case in ("S265", "S266", "S267", "S272")}


def dimensions(case):
    return (62, 34, 32) if case == "S272" else (58, 30, 28)


def checks(case, part):
    import math
    import numpy as np
    from .axial_checks import blind_bore
    from .prototype_checker import (
        cylindrical_faces,
        evaluator,
        face_bounds,
        nominal,
        rectangle_frame,
        stock,
    )

    e = evaluator()
    width, d, _ = dimensions(case)
    origin, frame, sizes = rectangle_frame(part)
    boss_axis = e.axis_of(part, stock(d))
    linear = frame[2]
    same = e.within
    top = float(sizes[2])

    def body():
        if (
            not same(sizes[0], 88)
            or not same(sizes[1], width)
            or (not boss_axis.coaxial(origin, linear))
        ):
            return False
        if case == "S272":
            if not same(top, 42):
                return False
        elif not 34 - e.LIN <= top <= 42 + e.LIN:
            return False
        foot = [
            f
            for f in part.faces
            if f["type"] == "plane" and abs(f["normal"] @ linear) < 0.001
        ]
        side_count = 0
        for f in foot:
            lo, hi = face_bounds(f, origin, frame)
            if same(lo[2], 0) and same(hi[2], 10):
                side_count += 1
        boss = cylindrical_faces(part, boss_axis, "ext", d)
        z = [
            float(np.dot(np.asarray(v.toTuple()) - origin, linear))
            for face in boss
            for v in face["face"].Vertices()
        ]
        return side_count == 4 and bool(z) and same(min(z), 10) and same(max(z), top)

    def flat():
        walls = []
        for f in part.faces:
            if f["type"] != "plane" or abs(f["normal"] @ linear) >= 0.001:
                continue
            lo, hi = face_bounds(f, origin, frame)
            if lo[2] > 10 + e.LIN and hi[2] < top - e.LIN:
                walls.append(f)
        if len(walls) != 1:
            return False
        wall = walls[0]
        lo, hi = face_bounds(wall, origin, frame)
        return (
            same(hi[2] - lo[2], 12)
            and same((hi[2] + lo[2]) / 2, (10 + top) / 2)
            and same(abs((wall["point"] - boss_axis.p) @ wall["normal"]), 13)
        )

    def corners():
        observed = set()
        for f in part.faces:
            if (
                f["type"] != "cyl"
                or f["kind"] != "ext"
                or (not same(f["r"], 2))
                or (not e.parallel(f["dir"], linear))
            ):
                continue
            lo, hi = face_bounds(f, origin, frame)
            x, y, _ = frame @ (f["loc"] - origin)
            if (
                same(abs(x), 42)
                and same(abs(y), width / 2 - 2)
                and same(lo[2], 0)
                and same(hi[2], 10)
                and same(f["u"][1] - f["u"][0], math.pi / 2)
            ):
                observed.add((x > 0, y > 0))
        return len(observed) == 4

    def blind():
        end_of_boss = boss_axis.t(origin + top * linear)
        floor = boss_axis.t(origin + 18 * linear)
        ends = part.span(boss_axis)
        end = "min" if same(end_of_boss, ends[0]) else "max"
        return blind_bore(part, d, 10, abs(end_of_boss - floor), (end,))

    feature = {
        "S265": flat,
        "S266": lambda: nominal(
            part, "cyl", d=12, kind="int", count=1, axis=stock(d), through=True
        ),
        "S267": corners,
        "S272": blind,
    }[case]
    return [body, feature]
