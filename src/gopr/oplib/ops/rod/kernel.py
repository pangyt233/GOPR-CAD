"""Circular rod along a tangent-connected planar line/arc centerline."""

import math
from gopr.vec import Plane, Axis, CylFace, add, sub, mul, norm, cross, unit, rotate
from ...types import TorusFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary, inherited_ports


def validate(p):
    p = parameters("rod", p)
    arcs = 0
    for i, item in enumerate(p["path"]):
        if "arc" not in item:
            continue
        arcs += 1
        a = item["arc"]
        path = f"rod.params.path[{i}].arc"
        if a["radius"] <= p["d"] / 2:
            raise LibraryError(
                path + ".radius",
                "bend radius > rod radius",
                a["radius"],
                [f"radius > {p['d'] / 2}"],
            )
        if a["angle_degrees"] == 0 or abs(a["angle_degrees"]) > 360:
            raise LibraryError(
                path + ".angle_degrees",
                "0 < abs(angle) <= 360",
                a["angle_degrees"],
                ["-360..0", "0..360"],
            )
        if abs(a["angle_degrees"]) == 360 and len(p["path"]) != 1:
            raise LibraryError(
                path + ".angle_degrees",
                "a complete circle is the entire path",
                a["angle_degrees"],
                ["single full circle", "partial arc"],
            )
    if not arcs:
        raise LibraryError(
            "rod.params.path",
            "at least one circular arc; straight rods use cylinder",
            p["path"],
            ["arc", "cylinder"],
        )
    from ._pathcheck import check

    segments, end, tangent = _segments(p)
    check(segments, p["d"] / 2, _closed(end, tangent))
    return p


def _segments(p):
    point = (0, 0, 0)
    tangent = (0, 0, 1)
    out = []
    arc_index = 0
    for i, item in enumerate(p["path"]):
        if "line" in item:
            length = item["line"]
            end = add(point, mul(tangent, length))
            out.append(
                dict(
                    kind="line",
                    index=i,
                    start=point,
                    end=end,
                    tangent=tangent,
                    length=length,
                )
            )
        else:
            a = item["arc"]
            R, angle = a["radius"], a["angle_degrees"]
            sign = 1 if angle > 0 else -1
            right = cross((0, 1, 0), tangent)
            center = add(point, mul(right, sign * R))
            radial = sub(point, center)
            end = add(center, rotate(radial, (0, 1, 0), angle))
            mid = add(center, rotate(radial, (0, 1, 0), angle / 2))
            out.append(
                dict(
                    kind="arc",
                    index=arc_index,
                    start=point,
                    end=end,
                    tangent=tangent,
                    center=center,
                    radius=R,
                    angle=angle,
                    mid=mid,
                    mid_tangent=rotate(tangent, (0, 1, 0), angle / 2),
                )
            )
            tangent = rotate(tangent, (0, 1, 0), angle)
            arc_index += 1
        point = end
    return out, point, tangent


def _closed(end, tangent):
    return norm(end) < 1e-8 and norm(sub(tangent, (0, 0, 1))) < 1e-8


def ports(p):
    p = validate(p)
    segments, end, tangent = _segments(p)
    r = p["d"] / 2
    out = {"axis_start": Axis((0, 0, 0), (0, 0, 1)), "axis_end": Axis(end, tangent)}
    if not _closed(end, tangent):
        out["start"] = Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0))
        out["end"] = Plane(end, tangent, cross((0, 1, 0), tangent), (0, 1, 0))
    for s in segments:
        i = s["index"]
        if s["kind"] == "line":
            out[f"seg{i}"] = CylFace(s["start"], s["tangent"], r, 0, s["length"], True)
        else:
            out[f"arc{i}"] = TorusFace(s["center"], (0, 1, 0), s["radius"], r, True)
            normal = unit(sub(s["mid"], s["center"]))
            u = s["mid_tangent"]
            out[f"arc_mid{i}"] = Plane(s["mid"], normal, u, cross(normal, u))
    return out


def bbox(p):
    p = validate(p)
    segments, _, _ = _segments(p)
    r = p["d"] / 2
    points = []
    for s in segments:
        if s["kind"] == "line":
            for end in (s["start"], s["end"]):
                reach = [r * math.sqrt(max(0, 1 - t * t)) for t in s["tangent"]]
                points.extend(
                    [
                        tuple(end[i] + sign * reach[i] for i in range(3))
                        for sign in (-1, 1)
                    ]
                )
        else:
            radial = sub(s["start"], s["center"])
            a = math.atan2(radial[2], radial[0])
            b = a - math.radians(s["angle"])
            lo, hi = sorted((a, b))
            angles = [a, b] + [
                k * math.pi / 2
                for k in range(
                    math.ceil(lo / (math.pi / 2)), math.floor(hi / (math.pi / 2)) + 1
                )
            ]
            for theta in angles:
                for rho in (s["radius"] - r, s["radius"] + r):
                    points.append(
                        (
                            s["center"][0] + rho * math.cos(theta),
                            -r,
                            s["center"][2] + rho * math.sin(theta),
                        )
                    )
                    points.append(
                        (
                            s["center"][0] + rho * math.cos(theta),
                            r,
                            s["center"][2] + rho * math.sin(theta),
                        )
                    )
    return tuple(min(v[i] for v in points) for i in range(3)), tuple(
        max(v[i] for v in points) for i in range(3)
    )


@cad_boundary("rod")
def make_with_ports(p):
    p = validate(p)
    segments, end, tangent = _segments(p)
    r = p["d"] / 2
    closed = _closed(end, tangent)
    import cadquery as cq
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeTorus, BRepPrimAPI_MakeCylinder
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.TopTools import TopTools_ListOfShape

    pieces = []
    mappings = []
    length = 0
    for ordinal, s in enumerate(segments):
        if s["kind"] == "line":
            axes = gp_Ax2(gp_Pnt(*s["start"]), gp_Dir(*s["tangent"]))
            builder = BRepPrimAPI_MakeCylinder(axes, r, s["length"], 2 * math.pi)
            shape = cq.Shape.cast(builder.Shape())
            primitive = builder.Cylinder()
            named = {f"seg{s['index']}": (cq.Face(primitive.LateralFace()),)}
            if not closed and ordinal == 0:
                named["start"] = (cq.Face(primitive.BottomFace()),)
            if not closed and ordinal == len(segments) - 1:
                named["end"] = (cq.Face(primitive.TopFace()),)
            length += s["length"]
        else:
            normal = (0, 1 if s["angle"] > 0 else -1, 0)
            radial = unit(sub(s["start"], s["center"]))
            axes = gp_Ax2(gp_Pnt(*s["center"]), gp_Dir(*normal), gp_Dir(*radial))
            builder = (
                BRepPrimAPI_MakeTorus(axes, s["radius"], r)
                if abs(s["angle"]) == 360
                else BRepPrimAPI_MakeTorus(
                    axes, s["radius"], r, math.radians(abs(s["angle"]))
                )
            )
            shape = cq.Shape.cast(builder.Shape())
            primitive = builder.Torus()
            named = {f"arc{s['index']}": (cq.Face(primitive.LateralFace()),)}
            if not closed and ordinal == 0:
                named["start"] = (cq.Face(primitive.StartFace()),)
            if not closed and ordinal == len(segments) - 1:
                named["end"] = (cq.Face(primitive.EndFace()),)
            length += s["radius"] * math.radians(abs(s["angle"]))
        pieces.append(shape)
        mappings.append(named)
    result = pieces[0]
    faces = mappings[0]
    if len(pieces) > 1:
        # Same multi-argument native fuse as CadQuery, retaining its history.
        algorithm = BRepAlgoAPI_Fuse()
        args = TopTools_ListOfShape()
        tools = TopTools_ListOfShape()
        args.Append(pieces[0].wrapped)
        for piece in pieces[1:]:
            tools.Append(piece.wrapped)
        algorithm.SetArguments(args)
        algorithm.SetTools(tools)
        algorithm.SetRunParallel(True)
        algorithm.Build()
        result = cq.Shape.cast(algorithm.Shape())
        faces = inherited_ports(result, algorithm, *mappings)
    expected = math.pi * r * r * length
    if (
        not result.isValid()
        or len(result.Solids()) != 1
        or abs(result.Volume() - expected) > 1e-6 * expected
    ):
        raise LibraryError(
            "rod.params.path",
            "one valid non-self-overlapping swept rod",
            p["path"],
            ["nonintersecting tangent-connected path"],
        )
    return result, faces


def make(p):
    return make_with_ports(p)[0]
