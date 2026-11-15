"""Unequal-radius cone/frustum; a zero-radius end has no physical plane."""

from gopr.vec import Plane, Axis
from ...types import ConeFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary


def validate(p):
    p = parameters("cone", p)
    if p["d1"] == p["d2"]:
        raise LibraryError(
            "cone.params.d2",
            "different from d1; use cylinder for equal diameters",
            p["d2"],
            ["d2 < d1", "d2 > d1"],
        )
    return p


def ports(p):
    p = validate(p)
    h = p["h"]
    out = {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "side": ConeFace((0, 0, 0), (0, 0, 1), p["d1"] / 2, p["d2"] / 2, 0, h, True),
    }
    if p["d1"] > 0:
        out["bottom"] = Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0))
    if p["d2"] > 0:
        out["top"] = Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0))
    return out


def bbox(p):
    p = validate(p)
    r = max(p["d1"], p["d2"]) / 2
    return (-r, -r, 0), (r, r, p["h"])


@cad_boundary("cone")
def make_with_ports(p):
    p = validate(p)
    import math
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir

    maker = BRepPrimAPI_MakeCone(
        gp_Ax2(gp_Pnt(), gp_Dir(0, 0, 1)), p["d1"] / 2, p["d2"] / 2, p["h"], 2 * math.pi
    )
    shape = cq.Solid(maker.Shape())
    primitive = maker.Cone()
    faces = {"side": (cq.Face(primitive.LateralFace()),)}
    if p["d1"] > 0:
        faces["bottom"] = (cq.Face(primitive.BottomFace()),)
    if p["d2"] > 0:
        faces["top"] = (cq.Face(primitive.TopFace()),)
    return shape, faces


def make(p):
    return make_with_ports(p)[0]
