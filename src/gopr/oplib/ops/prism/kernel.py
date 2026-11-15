"""Regular prism with optional rotational corner chamfers at its ends."""

import math
from gopr.vec import Plane, Axis
from ...types import ConeFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary, profile_prism, inherited_ports


def _chamfer(p):
    ch = p["corner_chamfer"]
    if ch == "none":
        return "none", 0, 0, 0
    kind = next(iter(ch))
    d = ch[kind]["d"]
    angle = math.radians(ch[kind]["angle"])
    R = p["s"] / (2 * math.cos(math.pi / p["n"]))
    return kind, d / 2, angle, (R - d / 2) * math.tan(angle)


def validate(p):
    p = parameters("prism", p)
    if p["n"] == 4:
        raise LibraryError(
            "prism.params.n",
            "n >= 3 and n != 4; square bodies use block",
            p["n"],
            ["3", "5 or more", "block"],
        )
    kind, r, angle, depth = _chamfer(p)
    if kind != "none":
        R = p["s"] / (2 * math.cos(math.pi / p["n"]))
        if r >= R:
            raise LibraryError(
                "prism.params.corner_chamfer." + kind + ".d",
                "end limiting-circle diameter < polygon circumdiameter",
                2 * r,
                [f"d < {2 * R}", "none"],
            )
        count = 2 if kind == "both" else 1
        if count * depth >= p["h"]:
            raise LibraryError(
                "prism.params.corner_chamfer." + kind,
                "chamfers leave a positive unchamfered axial band",
                count * depth,
                [f"total chamfer height < {p['h']}"],
            )
    return p


def _vertices(p):
    R = p["s"] / (2 * math.cos(math.pi / p["n"]))
    return [
        (R * math.cos(2 * math.pi * i / p["n"]), R * math.sin(2 * math.pi * i / p["n"]))
        for i in range(p["n"])
    ]


def ports(p):
    p = validate(p)
    n, h = p["n"], p["h"]
    a = p["s"] / 2
    out = {
        "top": Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "bottom": Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "axis": Axis((0, 0, 0), (0, 0, 1)),
    }
    for i in range(n):
        phi = (2 * i + 1) * math.pi / n
        c, s = math.cos(phi), math.sin(phi)
        out[f"side{i}"] = Plane((a * c, a * s, h / 2), (c, s, 0), (-s, c, 0), (0, 0, 1))
        phi = i * math.pi / n
        c, s = math.cos(phi), math.sin(phi)
        out[f"sym{i}"] = Plane((0, 0, h / 2), (-s, c, 0), (0, 0, 1), (c, s, 0))
    kind, r, angle, depth = _chamfer(p)
    R = a / math.cos(math.pi / n)
    if kind in ("top", "both"):
        out["corner_top"] = ConeFace((0, 0, 0), (0, 0, 1), R, r, h - depth, h, True)
    if kind == "both":
        out["corner_bottom"] = ConeFace((0, 0, 0), (0, 0, 1), r, R, 0, depth, True)
    return out


def bbox(p):
    p = validate(p)
    xy = _vertices(p)
    return (min(x for x, y in xy), min(y for x, y in xy), 0), (
        max(x for x, y in xy),
        max(y for x, y in xy),
        p["h"],
    )


@cad_boundary("prism")
def make_with_ports(p):
    p = validate(p)
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir

    points = [cq.Vector(x, y, 0) for x, y in _vertices(p)]
    edges = {
        f"side{i}": cq.Edge.makeLine(point, points[(i + 1) % p["n"]])
        for i, point in enumerate(points)
    }
    part, faces = profile_prism(edges, p["h"])
    kind, r, angle, depth = _chamfer(p)
    if kind != "none":
        far = r + p["h"] / math.tan(angle)
        limits = [("corner_top", far, r)]
        if kind == "both":
            limits.append(("corner_bottom", r, far))
        for name, r1, r2 in limits:
            cone = BRepPrimAPI_MakeCone(
                gp_Ax2(gp_Pnt(), gp_Dir(0, 0, 1)), r1, r2, p["h"], 2 * math.pi
            )
            clip = cone.Shape()
            algorithm = BRepAlgoAPI_Common(part.wrapped, clip)
            algorithm.Build()
            part = cq.Shape.cast(algorithm.Shape())
            faces = inherited_ports(
                part, algorithm, faces, {name: (cq.Face(cone.Cone().LateralFace()),)}
            )
    return part, faces


def make(p):
    return make_with_ports(p)[0]
