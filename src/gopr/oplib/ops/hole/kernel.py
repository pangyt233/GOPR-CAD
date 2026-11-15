"""One revolved cutter: circular bore, optional head seat, optional drill tip."""

import math
from gopr.vec import Plane, Axis, CylFace
from ...types import ConeFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary, profile_revolve, InternalFace


def _head(p):
    head = p["head"]
    if head == "none":
        return "none", p["d"] / 2, 0
    name = next(iter(head))
    h = head[name]
    height = (
        h["depth"]
        if name == "counterbore"
        else (h["d"] - p["d"]) / (2 * math.tan(math.radians(h["angle"] / 2)))
    )
    return name, h["d"] / 2, height


def _tip(p):
    return (
        0
        if p["bottom"] == "flat"
        else p["d"] / (2 * math.tan(math.radians(p["bottom"]["drill"]["angle"] / 2)))
    )


def validate(p):
    p = parameters("hole", p)
    if p["head"] != "none":
        name = next(iter(p["head"]))
        head = p["head"][name]
        if head["d"] <= p["d"]:
            raise LibraryError(
                f"hole.params.head.{name}.d",
                "head diameter > bore diameter",
                head["d"],
                [f"d > {p['d']}"],
            )
        if _head(p)[2] >= p["depth"]:
            raise LibraryError(
                f"hole.params.head.{name}",
                "head height < full-diameter bore depth",
                _head(p)[2],
                [f"height < {p['depth']}"],
            )
    return p


def ports(p):
    p = validate(p)
    r = p["d"] / 2
    depth = p["depth"]
    name, R, h = _head(p)
    out = {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "wall": CylFace((0, 0, 0), (0, 0, 1), r, h, depth, False),
    }
    if name == "counterbore":
        out["head_wall"] = CylFace((0, 0, 0), (0, 0, 1), R, 0, h, False)
        out["head_floor"] = Plane((0, 0, h), (0, 0, -1), (1, 0, 0), (0, -1, 0))
    elif name == "countersink":
        out["head_wall"] = ConeFace((0, 0, 0), (0, 0, 1), R, r, 0, h, False)
    if p["bottom"] == "flat":
        out["floor"] = Plane((0, 0, depth), (0, 0, -1), (1, 0, 0), (0, -1, 0))
    else:
        out["tip"] = ConeFace((0, 0, 0), (0, 0, 1), r, 0, depth, depth + _tip(p), False)
    return out


def bbox(p):
    p = validate(p)
    R = _head(p)[1]
    return (-R, -R, 0), (R, R, p["depth"] + _tip(p))


@cad_boundary("hole")
def make_with_ports(p):
    p = validate(p)
    r = p["d"] / 2
    name, R, h = _head(p)
    import cadquery as cq

    edges = {}
    point = (0, 0)

    def line(label, end):
        nonlocal point
        edges[label] = cq.Edge.makeLine(
            cq.Vector(point[0], 0, point[1]), cq.Vector(end[0], 0, end[1])
        )
        point = end

    line(InternalFace("entry_cap"), (R, 0))
    if name == "counterbore":
        line("head_wall", (R, h))
        line("head_floor", (r, h))
    elif name == "countersink":
        line("head_wall", (r, h))
    line("wall", (r, p["depth"]))
    line("floor" if p["bottom"] == "flat" else "tip", (0, p["depth"] + _tip(p)))
    line(InternalFace("axis_profile"), (0, 0))
    return profile_revolve(edges)


def make(p):
    return make_with_ports(p)[0]


@cad_boundary("hole")
def bore_profile(p):
    """The constant bore section, independent of the relation's termination."""
    import cadquery as cq

    return cq.Face.makeFromWires(
        cq.Wire.makeCircle(p["d"] / 2, cq.Vector(), cq.Vector(0, 0, 1))
    )


@cad_boundary("hole")
def head_with_ports(p):
    """Explicit head seat only; union with the bore removes its internal cap."""
    p = validate(p)
    name, R, h = _head(p)
    if name == "none":
        raise LibraryError(
            "hole.head", "explicit head seat", name, ["counterbore", "countersink"]
        )
    import cadquery as cq

    r = p["d"] / 2
    pts = [(0, 0), (R, 0), (R if name == "counterbore" else r, h), (0, h)]
    labels = [
        InternalFace("entry_cap"),
        "head_wall",
        "head_floor" if name == "counterbore" else InternalFace("head_base"),
        InternalFace("axis_profile"),
    ]
    edges = {
        label: cq.Edge.makeLine(
            cq.Vector(*[pts[i][0], 0, pts[i][1]]),
            cq.Vector(*[pts[(i + 1) % 4][0], 0, pts[(i + 1) % 4][1]]),
        )
        for i, label in enumerate(labels)
    }
    return profile_revolve(edges)
