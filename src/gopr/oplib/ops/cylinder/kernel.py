"""Cylinder at z=0..h; datum planes are not physical source faces."""

from gopr.vec import Plane, Axis, CylFace
from .._common import parameters, cad_boundary


def validate(p):
    return parameters("cylinder", p)


def ports(p):
    p = validate(p)
    r, h = p["d"] / 2, p["h"]
    return {
        "top": Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "bottom": Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "side": CylFace((0, 0, 0), (0, 0, 1), r, 0, h, True),
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "mid_z": Plane((0, 0, h / 2), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "plane_x": Plane((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)),
        "plane_y": Plane((0, 0, 0), (0, 1, 0), (0, 0, 1), (1, 0, 0)),
    }


def bbox(p):
    p = validate(p)
    r = p["d"] / 2
    return (-r, -r, 0), (r, r, p["h"])


@cad_boundary("cylinder")
def make_with_ports(p):
    p = validate(p)
    import math
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir

    # Same native constructor and arguments used by CadQuery.makeCylinder.
    maker = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(), gp_Dir(0, 0, 1)), p["d"] / 2, p["h"], 2 * math.pi
    )
    shape = cq.Solid(maker.Shape())
    primitive = maker.Cylinder()
    faces = {
        name: (cq.Face(method()),)
        for name, method in [
            ("bottom", primitive.BottomFace),
            ("top", primitive.TopFace),
            ("side", primitive.LateralFace),
        ]
    }
    return shape, faces


def make(p):
    return make_with_ports(p)[0]
