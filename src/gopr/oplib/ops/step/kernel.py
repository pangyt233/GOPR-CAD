"""Open rectangular step cutter; length must be resolved before construction."""

from gopr.vec import Plane
from ...errors import LibraryError
from .._common import parameters, cad_boundary, InternalFace


def validate(p):
    p = parameters("step", p)
    if "length" not in p:
        raise LibraryError(
            "step.params.length",
            "explicit length or length resolved from host edge",
            None,
            ["length", "on_edge"],
        )
    return p


def ports(p):
    p = validate(p)
    w, d = p["width"], p["depth"]
    return {
        "floor": Plane((w / 2, 0, d), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "wall": Plane((w, 0, d / 2), (-1, 0, 0), (0, -1, 0), (0, 0, 1)),
    }


def bbox(p):
    p = validate(p)
    return (0, -p["length"] / 2, 0), (p["width"], p["length"] / 2, p["depth"])


@cad_boundary("step")
def make_with_ports(p):
    p = validate(p)
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt

    maker = BRepPrimAPI_MakeBox(
        gp_Pnt(0, -p["length"] / 2, 0), p["width"], p["length"], p["depth"]
    )
    shape = cq.Shape.cast(maker.Shape())
    labels = {
        "floor": "TopFace",
        "wall": "FrontFace",
        InternalFace("entry_z"): "BottomFace",
        InternalFace("entry_x"): "BackFace",
        InternalFace("extent_start"): "LeftFace",
        InternalFace("extent_end"): "RightFace",
    }
    return shape, {
        name: (cq.Face(getattr(maker, method)()),) for name, method in labels.items()
    }


def make(p):
    return make_with_ports(p)[0]
