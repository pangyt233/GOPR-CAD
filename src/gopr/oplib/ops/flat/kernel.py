"""Finite cylindrical segment cutter for a planar flat."""

import math
from gopr.vec import Plane
from ...errors import LibraryError
from .._common import parameters, cad_boundary, InternalFace, inherited_ports


def validate(p):
    p = parameters("flat", p)
    if p["depth"] >= 2 * p["radius"]:
        raise LibraryError(
            "flat.params.depth",
            "0 < depth < 2*host radius",
            p["depth"],
            [f"depth < {2 * p['radius']}"],
        )
    return p


def ports(p):
    p = validate(p)
    return {"face": Plane((0, 0, p["depth"]), (0, 0, -1), (1, 0, 0), (0, -1, 0))}


def bbox(p):
    p = validate(p)
    r, d = p["radius"], p["depth"]
    halfwidth = math.sqrt(d * (2 * r - d)) if d < r else r
    return (-halfwidth, -p["length"] / 2, 0), (halfwidth, p["length"] / 2, d)


@cad_boundary("flat")
def make_with_ports(p):
    p = validate(p)
    r, d, length = p["radius"], p["depth"], p["length"]
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeBox
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir

    stock = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0, -length / 2, r), gp_Dir(0, 1, 0)), r, length, 2 * math.pi
    )
    clip = BRepPrimAPI_MakeBox(gp_Pnt(-2 * r, -length / 2, 0), 4 * r, length, d)
    algorithm = BRepAlgoAPI_Common(stock.Shape(), clip.Shape())
    algorithm.Build()
    shape = cq.Shape.cast(algorithm.Shape())
    stock_faces = {
        InternalFace("host_boundary"): tuple(cq.Shape.cast(stock.Shape()).Faces())
    }
    clip_faces = {
        "face": (cq.Face(clip.TopFace()),),
        InternalFace("extent_boundary"): tuple(
            cq.Face(getattr(clip, method)())
            for method in (
                "BottomFace",
                "LeftFace",
                "RightFace",
                "FrontFace",
                "BackFace",
            )
        ),
    }
    return shape, inherited_ports(shape, algorithm, stock_faces, clip_faces)


def make(p):
    return make_with_ports(p)[0]
