"""Approved groove shapes and profile-specific physical surfaces."""

import math
from gopr.vec import Plane, Axis, CylFace
from ...types import ConeFace, RevolvedCircleFace
from ...errors import LibraryError
from .._common import parameters, cad_boundary, profile_revolve, InternalFace


def _slope(p):
    return (
        math.tan(math.radians(p["section"]["v"]["angle"] / 2))
        if isinstance(p["section"], dict)
        else 0
    )


def _half_extent(p):
    w, d = p["width"], p["depth"]
    return w * w / (8 * d) + d / 2 if p["section"] == "round" and d > w / 2 else w / 2


def validate(p):
    p = parameters("groove", p)
    face = p["mode"] == "endface"
    needed = "middle_d" if face else "radius"
    unused = "radius" if face else "middle_d"
    if needed not in p:
        raise LibraryError(
            "groove.params." + needed, "required " + needed + " for " + p["mode"], None
        )
    if unused in p:
        raise LibraryError(
            "groove.params." + unused,
            "absent for " + p["mode"],
            p[unused],
            ["omit " + unused],
        )
    if p["mode"] == "external" and p["depth"] >= p["radius"]:
        raise LibraryError(
            "groove.params.depth",
            "depth < host radius",
            p["depth"],
            [f"depth < {p['radius']}"],
        )
    if face and p["middle_d"] / 2 <= _half_extent(p):
        raise LibraryError(
            "groove.params.middle_d",
            "profile wholly outside rotation axis",
            p["middle_d"],
            [f"middle_d > {2 * _half_extent(p)}"],
        )
    bottom = p["width"] - 2 * p["depth"] * _slope(p)
    if bottom < -1e-12 * max(p["width"], 2 * p["depth"] * _slope(p)):
        raise LibraryError(
            "groove.params.section.v.angle",
            "width-2*depth*tan(angle/2) >= 0",
            p["section"],
            ["reduce depth or angle", "increase width"],
        )
    return p


def _rz(p, q, v):
    if p["mode"] == "endface":
        return p["middle_d"] / 2 + v, q
    return p["radius"] + (-q if p["mode"] == "external" else q), v


def bbox(p):
    p = validate(p)
    e = _half_extent(p)
    if p["mode"] == "endface":
        R = p["middle_d"] / 2 + e
        z0, z1 = 0, p["depth"]
    else:
        R = p["radius"] + (p["depth"] if p["mode"] == "internal" else 0)
        z0, z1 = -e, e
    return (-R, -R, z0), (R, R, z1)


def ports(p):
    p = validate(p)
    w, d = p["width"], p["depth"]
    out = {"axis": Axis((0, 0, 0), (0, 0, 1))}
    face = p["mode"] == "endface"
    R = p["middle_d"] / 2 if face else p["radius"]
    sign = -1 if p["mode"] == "external" else 1
    if p["section"] == "round":
        cr = w * w / (8 * d) + d / 2
        c = d - cr
        out["floor"] = RevolvedCircleFace(
            (0, 0, c if face else 0), (0, 0, 1), R if face else R + sign * c, cr
        )
        return out
    slope = _slope(p)
    b = w - 2 * d * slope
    if abs(b) <= 1e-12 * w:
        b = 0
    if face:
        if b:
            out["floor"] = Plane((R, 0, d), (0, 0, -1), (1, 0, 0), (0, -1, 0))
        for name, s in [("side_start", -1), ("side_end", 1)]:
            a, z = R + s * w / 2, R + s * b / 2
            out[name] = (
                CylFace((0, 0, 0), (0, 0, 1), a, 0, d, s < 0)
                if not slope
                else ConeFace((0, 0, 0), (0, 0, 1), a, z, 0, d, s < 0)
            )
    else:
        root = R + sign * d
        if b:
            out["floor"] = CylFace((0, 0, 0), (0, 0, 1), root, -b / 2, b / 2, sign < 0)
        if not slope:
            out["side_start"] = Plane((0, 0, -w / 2), (0, 0, 1), (1, 0, 0), (0, 1, 0))
            out["side_end"] = Plane((0, 0, w / 2), (0, 0, -1), (1, 0, 0), (0, -1, 0))
        else:
            out["side_start"] = ConeFace(
                (0, 0, 0), (0, 0, 1), R, root, -w / 2, -b / 2, sign < 0
            )
            out["side_end"] = ConeFace(
                (0, 0, 0), (0, 0, 1), root, R, b / 2, w / 2, sign < 0
            )
    return out


@cad_boundary("groove")
def make_with_ports(p):
    p = validate(p)
    w, d = p["width"], p["depth"]
    import cadquery as cq

    def point(q, v):
        r, z = _rz(p, q, v)
        return cq.Vector(r, 0, z)

    start, stop = point(0, -w / 2), point(0, w / 2)
    if p["section"] == "round":
        edges = {"floor": cq.Edge.makeThreePointArc(start, point(d, 0), stop)}
    else:
        b = w - 2 * d * _slope(p)
        if abs(b) <= 1e-12 * w:
            b = 0
        low, high = point(d, -b / 2), point(d, b / 2)
        edges = {"side_start": cq.Edge.makeLine(start, low)}
        if b:
            edges["floor"] = cq.Edge.makeLine(low, high)
        edges["side_end"] = cq.Edge.makeLine(high, stop)
    edges[InternalFace("entry_surface")] = cq.Edge.makeLine(stop, start)
    return profile_revolve(edges)


def make(p):
    return make_with_ports(p)[0]
