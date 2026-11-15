"""Right triangular stiffener in XZ, centered in thickness along Y."""

from gopr.vec import Plane, Axis, unit
from .._common import parameters, cad_boundary, profile_prism


def validate(p):
    return parameters("rib", p)


def ports(p):
    p = validate(p)
    a, b, t = p["a"], p["b"], p["t"]
    return {
        "slant": Plane((a / 2, 0, b / 2), unit((b, 0, a)), unit((a, 0, -b)), (0, 1, 0)),
        "side_neg": Plane((a / 3, -t / 2, b / 3), (0, -1, 0), (1, 0, 0), (0, 0, 1)),
        "side_pos": Plane((a / 3, t / 2, b / 3), (0, 1, 0), (-1, 0, 0), (0, 0, 1)),
        "base_x": Plane((0, 0, b / 2), (-1, 0, 0), (0, -1, 0), (0, 0, 1)),
        "base_z": Plane((a / 2, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "axis": Axis((0, 0, 0), (0, 0, 1)),
    }


def bbox(p):
    p = validate(p)
    return (0, -p["t"] / 2, 0), (p["a"], p["t"] / 2, p["b"])


@cad_boundary("rib")
def make_with_ports(p):
    p = validate(p)
    import cadquery as cq

    a, b, t = p["a"], p["b"], p["t"]
    vertices = [
        cq.Vector(0, -t / 2, 0),
        cq.Vector(a, -t / 2, 0),
        cq.Vector(0, -t / 2, b),
    ]
    edges = {
        name: cq.Edge.makeLine(vertices[i], vertices[(i + 1) % 3])
        for i, name in enumerate(("base_z", "slant", "base_x"))
    }
    return profile_prism(
        edges, t, direction=(0, 1, 0), cap_ports=("side_neg", "side_pos")
    )


def make(p):
    return make_with_ports(p)[0]
