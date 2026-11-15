"""Extruded rectangle with independently square/semicircular ends along X."""

from gopr.vec import Plane, Axis, CylFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary, profile_prism


def validate(p):
    p = parameters("block", p)
    rounds = sum(v == "round" for v in p["ends"].values())
    if p["l"] <= rounds * p["w"] / 2:
        raise LibraryError(
            "block.params.l",
            "positive straight side length after round ends",
            p["l"],
            [f"l > {rounds * p['w'] / 2}"],
        )
    return p


def ports(p):
    p = validate(p)
    l, w, h = p["l"], p["w"], p["h"]
    r = w / 2
    left = -l / 2 + (r if p["ends"]["start"] == "round" else 0)
    right = l / 2 - (r if p["ends"]["end"] == "round" else 0)
    out = {
        "top": Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "bottom": Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "yneg": Plane(
            ((left + right) / 2, -r, h / 2), (0, -1, 0), (1, 0, 0), (0, 0, 1)
        ),
        "ypos": Plane(((left + right) / 2, r, h / 2), (0, 1, 0), (-1, 0, 0), (0, 0, 1)),
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "mid_x": Plane((0, 0, h / 2), (1, 0, 0), (0, 1, 0), (0, 0, 1)),
        "mid_y": Plane((0, 0, h / 2), (0, 1, 0), (0, 0, 1), (1, 0, 0)),
        "mid_z": Plane((0, 0, h / 2), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
    }
    out["xneg"] = (
        CylFace((left, 0, 0), (0, 0, 1), r, 0, h, True)
        if p["ends"]["start"] == "round"
        else Plane((-l / 2, 0, h / 2), (-1, 0, 0), (0, -1, 0), (0, 0, 1))
    )
    out["xpos"] = (
        CylFace((right, 0, 0), (0, 0, 1), r, 0, h, True)
        if p["ends"]["end"] == "round"
        else Plane((l / 2, 0, h / 2), (1, 0, 0), (0, 1, 0), (0, 0, 1))
    )
    return out


def bbox(p):
    p = validate(p)
    return (-p["l"] / 2, -p["w"] / 2, 0), (p["l"] / 2, p["w"] / 2, p["h"])


@cad_boundary("block")
def make_with_ports(p):
    p = validate(p)
    l, w, h = p["l"], p["w"], p["h"]
    r = w / 2
    import cadquery as cq

    left = -l / 2 + (r if p["ends"]["start"] == "round" else 0)
    right = l / 2 - (r if p["ends"]["end"] == "round" else 0)
    a, b, c, d = [
        cq.Vector(x, y, 0) for x, y in ((left, -r), (right, -r), (right, r), (left, r))
    ]
    edges = {
        "yneg": cq.Edge.makeLine(a, b),
        "xpos": cq.Edge.makeThreePointArc(b, cq.Vector(l / 2, 0, 0), c)
        if p["ends"]["end"] == "round"
        else cq.Edge.makeLine(b, c),
        "ypos": cq.Edge.makeLine(c, d),
        "xneg": cq.Edge.makeThreePointArc(d, cq.Vector(-l / 2, 0, 0), a)
        if p["ends"]["start"] == "round"
        else cq.Edge.makeLine(d, a),
    }
    return profile_prism(edges, h)


def make(p):
    return make_with_ports(p)[0]
