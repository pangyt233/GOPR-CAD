"""Mechanical requirement checks and fixed case parameters."""

from .opening_designs import BOXES, HOLES, REBATES, SLOTS
from .plate_checks import (
    centered_bore,
    find_floor,
    frame,
    measured_pocket,
    slot_position,
    straight_bores,
)
from .prototype_checker import evaluator, face_bounds


def checks_for(task, part):
    e = evaluator()
    origin, axes, dims = frame(part)
    l, w, h = BOXES[task]
    outward = [
        p for p in part.faces if p["type"] == "plane" and p["normal"] @ axes[2] > 0.999
    ]
    position = lambda p: (p - origin) @ axes.T
    same = lambda a, b: e.within(float(a), b)

    def bounds(face):
        return face_bounds(face, origin, axes)

    def blank():
        if not same(dims[0], l) or not same(dims[1], w):
            return False
        if task == "D18":
            return any((same(position(f["point"])[2], h) for f in outward))
        if task == "R09":
            ends = e.cyl_groups(part, w, "ext")
            if len(ends) != 2 or not all(
                (
                    same(abs(position(g["axis"].p)[0]), (l - w) / 2)
                    and same(position(g["axis"].p)[1], 0)
                    for g in ends
                )
            ):
                return False
        return same(dims[2], h)

    def rebate_sign():
        width, depth = REBATES[task]
        matching = []
        for face in outward:
            a, b = bounds(face)
            if (
                not same(a[2], h - depth)
                or not same(b[0] - a[0], l)
                or (not same(b[1] - a[1], width))
            ):
                continue
            for sign in (-1, 1):
                if any((same(bound, sign * w / 2) for bound in (a[1], b[1]))):
                    matching.append(sign)
        return matching[0] if len(matching) == 1 else None

    def clear_openings(count):
        return any(
            (
                p["type"] == "plane"
                and p["normal"] @ axes[2] < -0.999
                and same(position(p["point"])[2], 0)
                and (len(p["face"].innerWires()) == count)
                for p in part.faces
            )
        )

    def landing_clean():
        return (
            clear_openings(3)
            and bool(outward)
            and all(
                (
                    same(position(f["point"])[2], h)
                    and len(f["face"].innerWires()) == 3
                    for f in outward
                )
            )
        )

    def hole_pair():
        d, x, y = HOLES[task]
        sign = rebate_sign() if task == "R11" else 1
        if sign is None:
            return False
        pairs = straight_bores(part, d, origin, axes)
        return len(pairs) == 2 and all(
            (
                same(px, qx) and same(py, y * sign)
                for (px, py), qx in zip(pairs, (-x, x))
            )
        )

    def slot_loc():
        length, width, _ = SLOTS[task]
        return slot_position(part, origin, axes, length, width, h)

    def slot_ok():
        x = slot_loc()
        return x is not None and same(abs(x), abs(SLOTS[task][2]))

    def post_loc():
        candidates = []
        for g in e.cyl_groups(part, 26, "ext"):
            ax = g["axis"]
            xyz = position(ax.p)
            if (
                e.parallel(ax.d, axes[2])
                and same(xyz[1], 0)
                and all(
                    (
                        same(bounds(f)[0][2], h) and same(bounds(f)[1][2], h + 20)
                        for f in g["faces"]
                    )
                )
            ):
                candidates.append(xyz[0])
        return candidates[0] if len(candidates) == 1 else None

    def post_ok():
        x = post_loc()
        return x is not None and same(abs(x), 20)

    def opposite_regions():
        post = post_loc()
        slot = slot_loc()
        return (
            post is not None
            and slot is not None
            and (slot * post < 0)
            and (abs(slot - post) > 25)
        )

    def pocket_ok():
        f = find_floor(part, origin, axes, h)
        measured = measured_pocket(part, origin, axes, h, f, 0)
        return measured is not None and all(
            (same(a, b) for a, b in zip(measured, (0, 0, 34, 22, 9)))
        )

    rebate = lambda: rebate_sign() is not None
    mapping = {
        "D10": [blank, hole_pair, slot_ok, landing_clean],
        "D14": [blank, rebate, slot_ok, lambda: hole_pair() and clear_openings(3)],
        "D18": [blank, post_ok, slot_ok, opposite_regions],
        "R09": [blank, hole_pair, slot_ok, lambda: clear_openings(3)],
        "R11": [blank, rebate, hole_pair],
        "R15": [blank, pocket_ok, rebate, lambda: centered_bore(part, 8, origin, axes)],
    }
    return mapping[task]
