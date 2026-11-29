"""Mechanical requirement checks and fixed case parameters."""

import math
from .axial_checks import blind_bore, cone_dims, joined_cylinders
from .prototype_checker import axis_span, cylindrical_faces, evaluator, nominal, stock
from .turned_designs import BORES, CHAMFERS, CONES, FLATS, GROOVES, STOCK


def checks_for(task, part):
    e = evaluator()
    d, h, d1, h1 = STOCK[task]
    axis = e.axis_of(part, stock(d))
    same = lambda a, b: e.within(float(a), b)
    limits = part.span(axis)
    spans = [e._cyl_interval(axis, f) for f in cylindrical_faces(part, axis, "ext", d)]
    if not spans:
        return [lambda: False] * (
            5 if task in ("R05", "T22") else 3 if task == "R07" else 4
        )
    direction = 1 if any((same(lo, limits[0]) for lo, _ in spans)) else -1
    foot, tip = limits if direction == 1 else limits[::-1]
    base = lambda: same(max((hi for _, hi in spans)) - min((lo for lo, _ in spans)), h)
    smaller = lambda: joined_cylinders(part, d, d1, h1)
    taper = lambda: cone_dims(part, d, *CONES[task], connected=True)

    def bore():
        width, depth = BORES[task]
        if depth is not None:
            side = "max" if direction == 1 else "min"
            return blind_bore(part, d, width, depth, (side,))
        return nominal(
            part, "cyl", d=width, kind="int", axis=stock(d), count=1, through=True
        )

    def flat():
        host, depth, ll, z, count = FLATS[task]
        x = (d1 if host else d) / 2 - depth
        pos = foot + direction * (z + (h if host else 0))
        faces = []
        for f in part.faces:
            if f["type"] != "plane" or abs(axis.d @ f["normal"]) > 0.001:
                continue
            a, b = axis_span(axis, f)
            if (
                same((f["point"] - axis.p) @ f["normal"], x)
                and same(b - a, ll)
                and same((a + b) / 2, pos)
            ):
                faces.append(f)
        return len(faces) == count and (
            count == 1 or faces[0]["normal"] @ faces[1]["normal"] < -0.999
        )

    def groove():
        w, depth, z, internal = GROOVES[task]
        pos = tip - direction * z if internal else foot + direction * z
        target = BORES[task][0] + 2 * depth if internal else d - 2 * depth
        return any(
            (
                same(b - a, w) and same((a + b) / 2, pos)
                for face in cylindrical_faces(
                    part, axis, "int" if internal else "ext", target
                )
                for a, b in (e._cyl_interval(axis, face),)
            )
        )

    def chamfer():
        size, internal = CHAMFERS[task]
        return any(
            (
                f["kind"] == ("int" if internal else "ext")
                and same(f["semi"], 45)
                and same(b - a, size)
                and same(tip, b if direction == 1 else a)
                for f in e._coaxial_faces(part, axis, "cone")
                for a, b in (axis_span(axis, f),)
            )
        )

    if task == "R01":
        return [base, taper, flat, bore]
    if task == "R03":

        def stepped():
            shoulder = foot + direction * h
            return (
                base()
                and same(abs(tip - shoulder), h1)
                and any(
                    (
                        same(a if direction == 1 else b, shoulder) and b - a > e.LIN
                        for f in cylindrical_faces(part, axis, "ext", d1)
                        for a, b in (e._cyl_interval(axis, f),)
                    )
                )
            )

        return [stepped, bore, flat, chamfer]
    if task == "R05":

        def pattern():
            return nominal(
                part,
                "holes",
                d=6,
                count=6,
                axis=stock(d),
                pcd=64,
                equal=True,
                through=True,
            )

        return [base, smaller, bore, pattern, groove]
    if task == "R07":
        return [base, taper, bore]
    if task == "D19":
        return [base, taper, bore, chamfer]
    if task == "T18":
        return [base, taper, groove, flat]
    if task == "T22":
        return [base, smaller, bore, groove, flat]
    if task == "T26":

        def gland():
            if not all(
                (
                    any(
                        (
                            same(b - a, 2) and same(foot, a if direction == 1 else b)
                            for f in cylindrical_faces(part, axis, k, diameter)
                            for a, b in (e._cyl_interval(axis, f),)
                        )
                    )
                    for k, diameter in (("ext", 40), ("int", 48))
                )
            ):
                return False
            return any(
                (
                    f["type"] == "plane"
                    and same(axis.t(f["point"]), foot + direction * 2)
                    and same(f["face"].Area(), math.pi * (24**2 - 20**2))
                    for f in part.faces
                )
            )

        return [base, taper, bore, gland]
    raise KeyError(task)
