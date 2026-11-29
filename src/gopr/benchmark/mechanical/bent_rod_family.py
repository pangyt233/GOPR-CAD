"""Mechanical requirement checks and fixed case parameters."""

import math

CASES = {
    "R109": (6, (32, 24, 20), ((18, 180), (16, -90))),
    "R110": (6, (30, 26, 36, 22), ((15, 90), (15, -90), (15, 90))),
    "R112": (6, (34, 22, 30), ((17, 180), (20, -180))),
    "R116": (6, (30, 25, 32, 24), ((16, 45), (20, -90), (16, 45))),
    "S365": (8, (0, 0), ((38, math.degrees(78 / 38)),)),
    "S369": (8, (28, 97 - 22 * math.pi), ((22, 180),)),
    "S375": (6, ((130 - 18 * math.pi) / 2,) * 2, ((18, 180),)),
}
FACTS = {case: ("G01",) for case in CASES}
CONTROLS = {}
for case, (d, legs, bends) in CASES.items():
    if case == "S365":
        options = (
            {"diameter": d + 1},
            {"arcs": ((38, math.degrees(90 / 38)),)},
            {"arcs": ((43, math.degrees(78 / 43)),)},
            {"legs": (6, 0)},
        )
    else:
        radius, angle = bends[0]
        options = (
            {"diameter": d + 1},
            {"legs": (legs[0] + 2, *legs[1:])},
            {"arcs": ((radius + 2, angle), *bends[1:])},
            {"arcs": ((radius, math.copysign(abs(angle) - 6, angle)), *bends[1:])},
        )
        if case in ("R109", "R110", "R116"):
            other, turn = bends[1]
            options += ({"arcs": (bends[0], (other, -turn), *bends[2:])},)
    CONTROLS[case] = tuple((("G01", option) for option in options))


def checks(case, part):
    import numpy as np
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from .prototype_checker import evaluator

    e = evaluator()
    diameter, legs, bends = CASES[case]
    faces = part.faces
    lines = [f for f in faces if f["type"] == "cyl" and f["kind"] == "ext"]
    arcs = [f for f in faces if f["type"] == "torus"]
    caps = [f for f in faces if f["type"] == "plane"]

    def equal(x, y, tol=None):
        return (
            e.within(float(x), float(y))
            if tol is None
            else e.within(float(x), float(y), tol)
        )

    def same_point(a, b):
        return equal(np.linalg.norm(a - b), 0)

    def proof():
        if (
            len(caps) != 2
            or len(lines) != sum((length > 0 for length in legs))
            or len(arcs) != len(bends)
        ):
            return False
        if len(lines) + len(arcs) + len(caps) != len(faces):
            return False
        r = diameter / 2
        if not all((equal(f["r"], r) for f in lines)) or not all(
            (equal(f["minor"], r) for f in arcs)
        ):
            return False
        normal = np.asarray(arcs[0]["dir"])
        origin = np.asarray(arcs[0]["loc"])
        if any(
            (
                abs(f["dir"] @ normal) < 0.999
                or not equal((f["loc"] - origin) @ normal, 0)
                for f in arcs
            )
        ):
            return False
        if any(
            (
                abs(f["dir"] @ normal) > 0.001
                or not equal((f["loc"] - origin) @ normal, 0)
                for f in lines
            )
        ):
            return False
        segments = []
        for f in lines:
            ax = e.Axis(f["loc"], f["dir"])
            a, b = e._cyl_interval(ax, f)
            segments.append(("line", b - a, 0, [ax.point(a), ax.point(b)], None, None))
        for f in arcs:
            edges = [
                edge
                for edge in f["face"].Edges()
                if edge.geomType() == "CIRCLE" and equal(edge.radius(), r)
            ]
            corners = []
            for edge in edges:
                center = np.asarray(edge.arcCenter().toTuple())
                if not any((same_point(center, known) for known in corners)):
                    corners.append(center)
            if len(corners) != 2:
                return False
            surface = BRepAdaptor_Surface(f["face"].wrapped)
            point = surface.Value(sum(f["u"]) / 2, 0)
            middle = np.array([point.X(), point.Y(), point.Z()])
            center = np.asarray(f["loc"])
            angle = math.degrees(f["u"][1] - f["u"][0])
            segments.append(("arc", f["major"], angle, corners, center, middle))
        tips = [np.asarray(f["face"].Center().toTuple()) for f in caps]
        if any((not equal(f["face"].Area(), math.pi * r * r) for f in caps)):
            return False

        def walk(start_index):
            current = tips[start_index]
            remain = list(segments)
            steps = []
            previous_dir = -caps[start_index]["normal"]
            while remain:
                connected = [
                    (i, j)
                    for i, segment in enumerate(remain)
                    for j, endpoint in enumerate(segment[3])
                    if same_point(current, endpoint)
                ]
                if len(connected) != 1:
                    return None
                index, entry = connected[0]
                op, v, theta, ends, center, middle = remain.pop(index)
                end = ends[1 - entry]
                if op == "line":
                    incoming = outgoing = (end - current) / v
                    angle_sign = 0
                else:
                    inward = current - center
                    turn = normal @ np.cross(inward, middle - center)
                    angle_sign = 1 if turn > 0 else -1
                    incoming = angle_sign * np.cross(normal, inward) / v
                    outgoing = angle_sign * np.cross(normal, end - center) / v
                if previous_dir @ incoming < 0.999:
                    return None
                previous_dir = outgoing
                steps.append((op, v, angle_sign * theta))
                current = end
            return (
                steps
                if same_point(current, tips[1 - start_index])
                and previous_dir @ caps[1 - start_index]["normal"] > 0.999
                else None
            )

        if case == "S365":
            radius = arcs[0]["major"]
            theta = arcs[0]["u"][1] - arcs[0]["u"][0]
            return (
                36 - e.LIN <= radius <= 40 + e.LIN
                and 70 - e.LIN <= radius * theta <= 85 + e.LIN
                and (0 < theta < math.pi)
                and (walk(0) is not None or walk(1) is not None)
            )
        expected = []
        for i, length in enumerate(legs):
            if length:
                expected.append(("line", length, 0))
            if i < len(bends):
                expected.append(("arc", *bends[i]))
        for start_index in (0, 1):
            actual = walk(start_index)
            if actual is None or len(actual) != len(expected):
                continue
            for orientation in (1, -1):
                if all(
                    (
                        o == p and equal(v, w) and equal(orientation * a, b, e.ANG)
                        for (o, v, a), (p, w, b) in zip(actual, expected)
                    )
                ):
                    return True
        return False

    return [proof]
