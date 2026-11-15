"""Closed noncircular pocket; optional central inscribed-circle drill tip."""

import math
from gopr.vec import Plane, Axis, CylFace
from ...types import ConeFace
from ...errors import LibraryError
from .._common import (
    parameters,
    cad_boundary,
    profile_prism,
    inherited_ports,
    InternalFace,
)


def validate(p):
    p = parameters("pocket", p)
    if "rect" in p["shape"]:
        q = p["shape"]["rect"]
        if q["r_corner"] >= min(q["l"], q["w"]) / 2:
            raise LibraryError(
                "pocket.params.shape.rect.r_corner",
                "0 <= r_corner < min(l,w)/2",
                q["r_corner"],
                [f"r_corner < {min(q['l'], q['w']) / 2}"],
            )
    return p


def _polygon(q):
    R = q["s"] / (2 * math.cos(math.pi / q["n"]))
    return [
        (R * math.cos(2 * math.pi * i / q["n"]), R * math.sin(2 * math.pi * i / q["n"]))
        for i in range(q["n"])
    ]


def _tip(p):
    if p["bottom"] == "flat":
        return 0, 0
    radius = (
        min(p["shape"]["rect"]["l"], p["shape"]["rect"]["w"]) / 2
        if "rect" in p["shape"]
        else p["shape"]["polygon"]["s"] / 2
    )
    return radius, radius / math.tan(math.radians(p["bottom"]["drill"]["angle"] / 2))


def ports(p):
    p = validate(p)
    h = p["depth"]
    out = {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "floor": Plane((0, 0, h), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
    }
    if "rect" in p["shape"]:
        q = p["shape"]["rect"]
        x, y, r = q["l"] / 2, q["w"] / 2, q["r_corner"]
        walls = [
            ((0, -y, h / 2), (0, 1, 0), (1, 0, 0)),
            ((x, 0, h / 2), (-1, 0, 0), (0, 1, 0)),
            ((0, y, h / 2), (0, -1, 0), (-1, 0, 0)),
            ((-x, 0, h / 2), (1, 0, 0), (0, -1, 0)),
        ]
        for i, (origin, normal, u) in enumerate(walls):
            out[f"wall{i}"] = Plane(origin, normal, u, (0, 0, -1))
        if r:
            for i, (cx, cy) in enumerate(
                [(x - r, -y + r), (x - r, y - r), (-x + r, y - r), (-x + r, -y + r)]
            ):
                out[f"corner{i}"] = CylFace((cx, cy, 0), (0, 0, 1), r, 0, h, False)
    else:
        q = p["shape"]["polygon"]
        a = q["s"] / 2
        for i in range(q["n"]):
            phi = (2 * i + 1) * math.pi / q["n"]
            c, s = math.cos(phi), math.sin(phi)
            out[f"wall{i}"] = Plane(
                (a * c, a * s, h / 2), (-c, -s, 0), (-s, c, 0), (0, 0, -1)
            )
    radius, tip = _tip(p)
    if tip:
        out["tip"] = ConeFace((0, 0, 0), (0, 0, 1), radius, 0, h, h + tip, False)
    return out


def bbox(p):
    p = validate(p)
    if "rect" in p["shape"]:
        q = p["shape"]["rect"]
        low = (-q["l"] / 2, -q["w"] / 2)
        high = (q["l"] / 2, q["w"] / 2)
    else:
        xy = _polygon(p["shape"]["polygon"])
        low = (min(x for x, y in xy), min(y for x, y in xy))
        high = (max(x for x, y in xy), max(y for x, y in xy))
    return (*low, 0), (*high, p["depth"] + _tip(p)[1])


@cad_boundary("pocket")
def make_with_ports(p):
    p = validate(p)
    import cadquery as cq

    if "polygon" in p["shape"]:
        points = [cq.Vector(x, y, 0) for x, y in _polygon(p["shape"]["polygon"])]
        edges = {
            f"wall{i}": cq.Edge.makeLine(a, points[(i + 1) % len(points)])
            for i, a in enumerate(points)
        }
    else:
        q = p["shape"]["rect"]
        x, y, r = q["l"] / 2, q["w"] / 2, q["r_corner"]
        if not r:
            points = [
                cq.Vector(a, b, 0) for a, b in ((-x, -y), (x, -y), (x, y), (-x, y))
            ]
            edges = {
                f"wall{i}": cq.Edge.makeLine(a, points[(i + 1) % 4])
                for i, a in enumerate(points)
            }
        else:
            t = r / math.sqrt(2)
            v = lambda a, b: cq.Vector(a, b, 0)
            ends = [
                ((-x + r, -y), (x - r, -y)),
                ((x, -y + r), (x, y - r)),
                ((x - r, y), (-x + r, y)),
                ((-x, y - r), (-x, -y + r)),
            ]
            mids = [
                (x - r + t, -y + r - t),
                (x - r + t, y - r + t),
                (-x + r - t, y - r + t),
                (-x + r - t, -y + r - t),
            ]
            edges = {}
            for i, (a, b) in enumerate(ends):
                edges[f"wall{i}"] = cq.Edge.makeLine(v(*a), v(*b))
                edges[f"corner{i}"] = cq.Edge.makeThreePointArc(
                    v(*b), v(*mids[i]), v(*ends[(i + 1) % 4][0])
                )
    body, faces = profile_prism(
        edges, p["depth"], cap_ports=(InternalFace("entry_cap"), "floor")
    )
    radius, tip = _tip(p)
    if tip:
        from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
        from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir

        cone = BRepPrimAPI_MakeCone(
            gp_Ax2(gp_Pnt(0, 0, p["depth"]), gp_Dir(0, 0, 1)),
            radius,
            0,
            tip,
            2 * math.pi,
        )
        algorithm = BRepAlgoAPI_Fuse(body.wrapped, cone.Shape())
        algorithm.Build()
        body = cq.Shape.cast(algorithm.Shape())
        faces = inherited_ports(
            body,
            algorithm,
            faces,
            {
                "tip": (cq.Face(cone.Cone().LateralFace()),),
                InternalFace("tip_base"): (cq.Face(cone.Cone().BottomFace()),),
            },
        )
    return body, faces


def make(p):
    return make_with_ports(p)[0]
