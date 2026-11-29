"""Mechanical requirement checks and fixed case parameters."""

import math

FACTS = {
    "S117": ("G01", "G02", "G04"),
    "S119": ("G01", "G02", "G03"),
    "S120": ("G01", "G02", "G04"),
    "S127": ("G01", "G02", "G04"),
    "S129": ("G01", "G02", "G03"),
    "S163": ("G01", "G02", "G03", "G05"),
    "S167": ("G01", "G02", "G04", "G05"),
    "S178": ("G01", "G02", "G03", "G04"),
    "S197": ("G01", "G02", "G03", "G05", "G06"),
}
GROOVES = {
    **dict.fromkeys(("S117", "S120", "S127", "S167"), (30, 4, 7, 1)),
    **dict.fromkeys(("S129", "S178"), (29, 3, 6, 0)),
}
CHAMFERS = {
    **dict.fromkeys(("S117", "S163"), (1, (0,))),
    **dict.fromkeys(("S119", "S167", "S197"), (0.8, (0, 1))),
}


def checks(case, part):
    from .axial_checks import flats
    from .prototype_checker import (
        axial_body,
        axis_span,
        cylindrical_faces,
        evaluator,
        stock,
    )

    e = evaluator()
    axis = e.axis_of(part, stock(52))
    ends = part.span(axis)
    match = e.within

    def body():
        bore = cylindrical_faces(part, axis, "int", 26)
        return (
            bool(bore)
            and axial_body(part, 52, 48)
            and (not part.runs_line(axis.p, axis.d, ends[0] - 0.1, ends[1] + 0.1))
        )

    def bevels():
        size, indices = CHAMFERS[case]
        found = set()
        for face in e._coaxial_faces(part, axis, "cone"):
            lo, hi = axis_span(axis, face)
            if any((match(t, end) for end in ends for t in (lo, hi))):
                apex = axis.t(face["apex"])
                radii = sorted(
                    (
                        abs(t - apex) * math.tan(math.radians(face["semi"]))
                        for t in (lo, hi)
                    )
                )
                if (
                    face["kind"] != "int"
                    or not match(face["semi"], 45, 0.5)
                    or (not match(hi - lo, size))
                    or (not match(radii[0], 13))
                    or (not match(radii[1], 13 + size))
                ):
                    return set()
                found.update(
                    (
                        i
                        for i, end in enumerate(ends)
                        if match(lo, end) or match(hi, end)
                    )
                )
        return found if len(found) == len(indices) else set()

    def groove_indices():
        d, width, offset, _ = GROOVES[case]
        faces = cylindrical_faces(part, axis, "int", d)
        if len(faces) != 1:
            return set()
        lo, hi = axis_span(axis, faces[0])
        if not match(hi - lo, width):
            return set()
        return {
            i for i, end in enumerate(ends) if match(abs((hi + lo) / 2 - end), offset)
        }

    def gland_indices():
        for i, end in enumerate(ends):
            floor = end + (2, -2)[i]
            lo, hi = sorted((end, floor))
            walls = all(
                (
                    any(
                        (
                            match(a, lo) and match(b, hi)
                            for f in cylindrical_faces(part, axis, kind, diameter)
                            for a, b in (axis_span(axis, f),)
                        )
                    )
                    for kind, diameter in (("ext", 35), ("int", 41))
                )
            )
            if walls and any(
                (
                    f["type"] == "plane"
                    and match(axis.t(f["point"]), floor)
                    and e.parallel(axis.d, f["normal"])
                    and match(f["face"].Area(), 114 * math.pi)
                    for f in part.faces
                )
            ):
                yield i

    def round_indices():
        found = set()
        for face in e._coaxial_faces(part, axis, "torus"):
            if not match(face["minor"], 1) or not match(
                face["major"] - face["minor"], 13
            ):
                continue
            lo, hi = axis_span(axis, face)
            found.update(
                (i for i, end in enumerate(ends) if match(lo, end) or match(hi, end))
            )
        return found if len(found) == 1 else set()

    def arc_indices():
        arcs = [
            f
            for f in e._coaxial_faces(part, axis, "torus")
            if match(f["minor"], 25 / 12 + 0.75)
            and match(f["major"] - f["minor"], 24.5)
        ]
        if len(arcs) != 1:
            return set()
        center = axis.t(arcs[0]["loc"])
        return {i for i, end in enumerate(ends) if match(abs(center - end), 8)}

    def indexing_flat():
        faces = [
            f
            for f in part.faces
            if f["type"] == "plane" and abs(f["normal"] @ axis.d) < 0.001
        ]
        if len(faces) != 1:
            return False
        face = faces[0]
        lo, hi = axis_span(axis, face)
        return (
            match(hi - lo, 12)
            and match((lo + hi) / 2, sum(ends) / 2)
            and match(abs((face["point"] - axis.p) @ face["normal"]), 24)
        )

    if case == "S117":

        def located_groove():
            stations, chamfers = (groove_indices(), bevels())
            return bool(stations and (not stations & chamfers))

        return [body, located_groove, lambda: bool(bevels())]
    if case == "S119":
        return [body, lambda: bool(bevels()), lambda: flats(part, 52, 3, 14)]
    if case == "S127":
        return [body, lambda: bool(groove_indices()), indexing_flat]
    if case == "S129":
        return [
            body,
            lambda: bool(groove_indices() & set(gland_indices())),
            lambda: len(set(gland_indices())) == 1,
        ]
    if case == "S120":
        return [
            body,
            lambda: bool(groove_indices() & round_indices()),
            lambda: bool(round_indices()),
        ]

    def pair():
        return flats(part, 52, 3, 14)

    def gland():
        return set(gland_indices())

    if case == "S163":
        return [body, lambda: bool(bevels()), pair, lambda: bool(gland() & bevels())]
    if case == "S167":
        return [
            body,
            lambda: bool(groove_indices() & arc_indices()),
            lambda: len(bevels()) == 2,
            lambda: bool(arc_indices()),
        ]
    if case == "S178":
        return [
            body,
            lambda: bool(groove_indices() - round_indices()),
            lambda: bool(round_indices()),
            pair,
        ]
    return [
        body,
        lambda: len(bevels()) == 2,
        pair,
        lambda: bool(arc_indices() - gland()),
        lambda: len(gland()) == 1,
    ]
