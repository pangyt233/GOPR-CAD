"""Spherical cap above z=0, including full spheres; top is always a datum."""

import math
from gopr.vec import Plane, Axis
from ...types import SphereFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary, inherited_ports


def validate(p):
    p = parameters("sphere", p)
    if p["h"] > 2 * p["r"]:
        raise LibraryError(
            "sphere.params.h", "0 < h <= 2*r", p["h"], [f"h <= {2 * p['r']}"]
        )
    return p


def ports(p):
    p = validate(p)
    r, h = p["r"], p["h"]
    out = {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "side": SphereFace((0, 0, h - r), r, True),
        "top": Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
    }
    if h < 2 * r:
        out["base"] = Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0))
    return out


def bbox(p):
    p = validate(p)
    r, h = p["r"], p["h"]
    extent = r if h >= r else math.sqrt(h * (2 * r - h))
    return (-extent, -extent, 0), (extent, extent, h)


@cad_boundary("sphere")
def make_with_ports(p):
    p = validate(p)
    r, h = p["r"], p["h"]
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere, BRepPrimAPI_MakeBox
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir

    maker = BRepPrimAPI_MakeSphere(
        gp_Ax2(gp_Pnt(0, 0, h - r), gp_Dir(0, 0, 1)),
        r,
        -math.pi / 2,
        math.pi / 2,
        2 * math.pi,
    )
    sphere = cq.Solid(maker.Shape())
    faces = {"side": (cq.Face(maker.Sphere().LateralFace()),)}
    if h == 2 * r:
        return sphere, faces
    clip = BRepPrimAPI_MakeBox(gp_Pnt(-2 * r, -2 * r, 0), 4 * r, 4 * r, h)
    algorithm = BRepAlgoAPI_Common(sphere.wrapped, clip.Shape())
    algorithm.Build()
    part = cq.Shape.cast(algorithm.Shape())
    return part, inherited_ports(
        part, algorithm, faces, {"base": (cq.Face(clip.BottomFace()),)}
    )


def make(p):
    return make_with_ports(p)[0]
