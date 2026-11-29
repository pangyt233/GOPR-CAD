"""Mechanical requirement checks and fixed case parameters."""

from functools import lru_cache
import math
import numpy as np
from .prototype_checker import evaluator
from .rod_designs import RODS


def check_rod(task, part):
    e = evaluator()
    diameter, prescribed_legs, _ = RODS[task]
    lines = [f for f in part.faces if f["type"] == "cyl" and f["kind"] == "ext"]
    bends = [f for f in part.faces if f["type"] == "torus"]
    caps = [f for f in part.faces if f["type"] == "plane"]
    uniform = (
        bool(lines or bends)
        and all((e.within(f["r"] * 2, diameter) for f in lines))
        and all((e.within(f["minor"] * 2, diameter) for f in bends))
    )
    lengths = []
    endpoints = []
    for line in lines:
        axis = e.Axis(line["loc"], line["dir"])
        low, high = e._cyl_interval(axis, line)
        lengths.append(high - low)
        ends = [axis.p + station * axis.d for station in (low, high)]
        endpoints.append(ends)
    directions_parallel = (
        len(lines) >= 2 and abs(np.dot(lines[0]["dir"], lines[-1]["dir"])) > 1 - 1e-05
    )
    planar = (
        bool(bends)
        and all(
            (
                abs(np.dot(bends[0]["dir"], b["dir"])) > 1 - 1e-05
                and e.within(np.dot(b["loc"] - bends[0]["loc"], bends[0]["dir"]), 0)
                for b in bends
            )
        )
        and all(
            (
                abs(line["dir"] @ bends[0]["dir"]) < 1e-05
                and e.within((line["loc"] - bends[0]["loc"]) @ bends[0]["dir"], 0)
                for line in lines
            )
        )
    )
    angles = [(b["u"][1] - b["u"][0]) * 180 / math.pi for b in bends]
    if task == "D05":
        single = len(bends) == 1
        return [
            uniform,
            single
            and e.within(bends[0]["major"], 22)
            and e.within(angles[0], 240, e.ANG),
            single and (not lines) and (len(caps) == 2),
        ]
    if task in ("S36", "T05"):
        if len(lines) != 3 or len(bends) != 2 or len(caps) != 2:
            return [uniform, False, False, False][: 3 if task == "T05" else 4]
        joints = []
        for ends in endpoints:
            joints.append(
                [
                    any(
                        (
                            e.within(np.linalg.norm(point - b["loc"]), b["major"])
                            for b in bends
                        )
                    )
                    for point in ends
                ]
            )
        middle = [i for i, joins in enumerate(joints) if all(joins)]
        outer = [i for i, joins in enumerate(joints) if sum(joins) == 1]
        expected = RODS[task]
        correct_order = (
            len(middle) == 1
            and len(outer) == 2
            and e.within(lengths[middle[0]], expected[1][1])
            and all(
                (
                    e.within(a, b)
                    for a, b in zip(
                        sorted((lengths[i] for i in outer)), sorted(expected[1][::2])
                    )
                )
            )
        )
        same_sense = False
        if len(outer) == 2:
            a, b = outer
            free_a, free_b = (joints[a].index(False), joints[b].index(False))
            enter = endpoints[a][1 - free_a] - endpoints[a][free_a]
            leave = endpoints[b][free_b] - endpoints[b][1 - free_b]
            same_sense = np.dot(enter, leave) / lengths[a] / lengths[b] > 1 - 1e-05
        bends_ok = (
            planar
            and len(middle) == 1
            and all((e.within(angle, 90, e.ANG) for angle in angles))
        )
        if task == "T05":

            def connected_to_length(index, wanted):
                joint = endpoints[index][joints[index].index(True)]
                return any(
                    (
                        e.within(b["major"], wanted)
                        and e.within(np.linalg.norm(joint - b["loc"]), b["major"])
                        and e.within(
                            e.line_dist(
                                lines[index]["loc"], lines[index]["dir"], b["loc"]
                            ),
                            b["major"],
                        )
                        for b in bends
                    )
                )

            pairs = sorted(zip(expected[1][::2], (r for r, a in expected[2])))
            by_length = sorted(outer, key=lambda i: lengths[i])
            paired = len(by_length) == 2 and all(
                (
                    connected_to_length(i, wanted)
                    for i, (_, wanted) in zip(by_length, pairs)
                )
            )
            return [uniform, correct_order and bends_ok and paired, same_sense]
        bends_ok = bends_ok and all((e.within(b["major"], 12) for b in bends))
        return [uniform, correct_order, bends_ok and same_sense, same_sense]
    if len(lines) != 2 or len(bends) != 1:
        return [uniform, False, False, planar if task == "D12" else False][
            : 3 if task in ("R17", "T13", "T31") else 4
        ]
    bend, angle = (bends[0], angles[0])
    joints, tips = ([], [])
    for ends in endpoints:
        near, far = sorted(ends, key=lambda point: np.linalg.norm(point - bend["loc"]))
        joints.append(near)
        tips.append(far)
    straight = (
        all((e.within(a, b) for a, b in zip(sorted(lengths), sorted(prescribed_legs))))
        if task != "S40"
        else e.within(lengths[0], lengths[1])
        and all((e.within(length, [30, 36]) for length in lengths))
    )
    tangent = planar and all(
        (
            e.within(e.line_dist(f["loc"], f["dir"], bend["loc"]), bend["major"])
            and e.within(np.linalg.norm(joint - bend["loc"]), bend["major"])
            for f, joint in zip(lines, joints)
        )
    )
    bend_ok = (
        e.within(bend["major"], RODS[task][2][0][0])
        and e.within(angle, 180, e.ANG)
        and tangent
    )
    spacing = e.line_dist(lines[1]["loc"], lines[0]["dir"], lines[0]["loc"])
    level = directions_parallel and e.within((tips[1] - tips[0]) @ lines[0]["dir"], 0)
    if task == "T13":
        return [
            uniform,
            straight and bend_ok,
            len(caps) == 2
            and all(
                (
                    e.within(f["face"].Area(), math.pi * (diameter / 2) ** 2)
                    and any(
                        (
                            e.within(
                                np.linalg.norm(
                                    np.array(f["face"].Center().toTuple()) - t
                                ),
                                0,
                            )
                            for t in tips
                        )
                    )
                    for f in caps
                )
            ),
        ]
    if task == "T31":
        return [
            uniform,
            straight,
            tangent
            and e.within(angle, 90, e.ANG)
            and e.within(bend["major"], 20)
            and e.within(bend["major"] - bend["minor"], 16),
        ]
    if task == "R17":
        return [
            uniform,
            straight and bend_ok,
            tangent and directions_parallel and e.within(spacing, 28) and (not level),
        ]
    if task == "R18":
        return [
            uniform,
            straight and tangent and directions_parallel,
            directions_parallel
            and e.within(spacing - lines[0]["r"] - lines[1]["r"], 50)
            and e.within(spacing, 60),
            bend_ok,
        ]
    if task == "D12":
        tip_a, tip_b = (tip - joint for tip, joint in zip(tips, joints))
        same_tip_direction = (
            np.dot(tip_a, tip_b) / np.linalg.norm(tip_a) / np.linalg.norm(tip_b)
            > 1 - 1e-05
        )
        return [uniform, straight and same_tip_direction, bend_ok, planar]
    placement = level and (task == "S40" or e.within(spacing, 32))
    return [uniform, straight and directions_parallel, bend_ok, placement]


def checks_for(task, part):
    measured = lru_cache(maxsize=1)(lambda: check_rod(task, part))
    return [
        lambda i=i: measured()[i]
        for i in range(3 if task in ("D05", "R17", "T05", "T13", "T31") else 4)
    ]
