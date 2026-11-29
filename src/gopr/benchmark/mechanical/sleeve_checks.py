"""Mechanical requirement checks and fixed case parameters."""

from .axial_checks import end_chamfers, radial_groups
from .prototype_checker import axis_span, evaluator, nominal
from .sleeve_designs import CHAMFER, FLATS, GROOVES, PORTS, STOCK


def checks_for(task, part):
    e = evaluator()
    nominal_od, h, nominal_id = STOCK[task]
    groups = e.cyl_groups(part, [1, 200], "ext")
    if not groups:
        return [lambda: False] * {"R08": 6, "T10": 3, "T16": 3, "T35": 3}.get(task, 4)
    axis = max(groups, key=lambda g: sum((f["face"].Area() for f in g["faces"])))[
        "axis"
    ]
    outer = max(
        (2 * f["r"] for f in e._coaxial_faces(part, axis, "cyl") if f["kind"] == "ext")
    )
    inner_faces = [f for f in e._coaxial_faces(part, axis, "cyl") if f["kind"] == "int"]
    inner = (
        2 * max(inner_faces, key=lambda f: f["face"].Area())["r"] if inner_faces else 0
    )
    a, b = part.span(axis)
    near = lambda x, y: e.within(float(x), y)
    length = lambda: near(b - a, h)
    body = lambda: length() and (
        outer <= (36 if task == "R04" else 32) + e.LIN
        if task in ("R04", "R08")
        else near(outer, nominal_od)
    )
    bore = (
        lambda: bool(inner_faces)
        and near(inner, [20.1, 20.3] if task == "R08" else nominal_id)
        and (not part.runs_line(axis.p, axis.d, a - 0.1, b + 0.1))
    )
    found = []
    if task in GROOVES:
        w, d, z, is_internal = GROOVES[task]
        for f in e._coaxial_faces(part, axis, "cyl"):
            if f["kind"] != ("int" if is_internal else "ext") or near(
                f["r"] * 2, inner if is_internal else outer
            ):
                continue
            lo, hi = e._cyl_interval(axis, f)
            center = (lo + hi) / 2
            if any((near(abs(center - edge), z) for edge in (a, b))):
                found.append((hi - lo, 2 * f["r"], center))
        groove = lambda: any(
            (near(width, w) and near(diam, d) for width, diam, _ in found)
        )
    if task in FLATS:
        depth, band, num = FLATS[task]
        flat_faces = []
        for f in part.faces:
            if f["type"] == "plane" and abs(f["normal"] @ axis.d) < 0.001:
                offset = (f["point"] - axis.p) @ f["normal"]
                lo, hi = axis_span(axis, f)
                if (
                    near(offset, outer / 2 - depth)
                    and near(hi - lo, band)
                    and near((lo + hi) / 2, (a + b) / 2)
                ):
                    flat_faces.append(f)

        def band_ok():
            return len(flat_faces) == num and (
                num == 1 or flat_faces[0]["normal"] @ flat_faces[1]["normal"] < -0.999
            )

    def port():
        d, z = PORTS[task]
        passages = radial_groups(part, axis, d)
        if len(passages) != 1:
            return False
        side = passages[0]["axis"]
        station = axis.t(side.p)
        if not any((near(abs(station - end), z) for end in (a, b))):
            return False
        base = axis.point(station)
        near_wall = (outer + inner) / 4
        pattern = sorted(
            [part.inside(base + sign * near_wall * side.d) for sign in (-1, 1)]
        )
        if pattern != [False, True]:
            return False
        if task == "T02":
            return any(
                (
                    abs(f["normal"] @ side.d) > 0.999
                    and (not part.inside(base + near_wall * f["normal"]))
                    for f in flat_faces
                )
            )
        return task != "R02" or any((near(station, center) for _, _, center in found))

    def no_other_openings():
        return (
            all(
                (
                    f["type"] != "cyl"
                    or f["kind"] != "int"
                    or axis.coaxial(f["loc"], f["dir"])
                    or near(2 * f["r"], 3)
                    for f in part.faces
                )
            )
            and len(radial_groups(part, axis, 3)) == 1
        )

    if task == "R02":
        return [body, bore, groove, port]
    if task == "R04":
        return [
            body,
            bore,
            band_ok,
            lambda: bool(inner_faces) and (outer - inner) / 2 - 1.5 >= 4 - e.LIN,
        ]
    if task == "R08":
        return [
            body,
            bore,
            lambda: bool(inner_faces) and (outer - inner) / 2 >= 4 - e.LIN,
            port,
            lambda: end_chamfers(part, outer, CHAMFER[task], 2),
            no_other_openings,
        ]
    if task == "T02":
        return [body, bore, band_ok, port]
    if task == "T10":
        return [body, bore, lambda: end_chamfers(part, outer, CHAMFER[task], 2)]
    if task == "T16":
        return [body, bore, groove]
    if task == "T29":
        return [
            body,
            bore,
            groove,
            lambda: any((near((diam - inner) / 2, 7) for _, diam, _ in found)),
        ]
    if task == "T35":
        return [
            body,
            bore,
            lambda: groove()
            and any((near((outer - diam) / 2, 4.95) for _, diam, _ in found)),
        ]
    if task == "T30":

        def holes():
            return nominal(
                part,
                "holes",
                d=8,
                count=6,
                axis={"cyl": outer, "kind": "ext"},
                pcd=64,
                equal=True,
                through=True,
            )

        def clearance():
            fins = [
                g
                for g in e.cyl_groups(part, 8, "int")
                if e.parallel(g["axis"].d, axis.d)
                and (not axis.coaxial(g["axis"].p, g["axis"].d))
            ]
            return len(fins) == 6 and all(
                (
                    near(gap, 12)
                    for g in fins
                    for radial in (e.line_dist(g["axis"].p, axis.d, axis.p),)
                    for gap in (radial - 4 - inner / 2, outer / 2 - radial - 4)
                )
            )

        return [body, bore, holes, clearance]
    raise KeyError(task)
