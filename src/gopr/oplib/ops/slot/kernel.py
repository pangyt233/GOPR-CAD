"""Straight slot tools; open lengths are resolved from the current workpiece."""

import math
from gopr.vec import Plane, Axis, CylFace, unit, cross
from ...types import ConeFace
from ...errors import LibraryError
from ...build import Origin
from .._common import (
    parameters,
    cad_boundary,
    profile_prism,
    inherited_ports,
    InternalFace,
)


def _slope(p):
    return (
        math.tan(math.radians(p["section"]["v"]["angle"] / 2))
        if isinstance(p["section"], dict)
        else 0
    )


def _span(p):
    r = p["width"] / 2
    s, e = p["ends"]["start"], p["ends"]["end"]
    if s == e == "round":
        return -(p["length"] / 2 - r), p["length"] / 2 - r
    return (
        r if s == "round" else p["span_start"],
        -r if e == "round" else p["span_end"],
    )


def validate(p):
    p = parameters("slot", p)
    closed = all(v == "round" for v in p["ends"].values())
    if closed:
        if "length" not in p or p["length"] <= p["width"]:
            raise LibraryError(
                "slot.params.length",
                "total length > width",
                p.get("length"),
                [f"length > {p['width']}"],
            )
    elif "length" in p:
        raise LibraryError(
            "slot.params.length", "absent for open ends", p["length"], ["omit length"]
        )
    for end, field in [("start", "span_start"), ("end", "span_end")]:
        needed = p["ends"][end] == "open"
        if needed and field not in p:
            raise LibraryError(
                "slot.params." + field,
                "extent resolved from current part",
                None,
                ["resolve open extent"],
            )
        if not needed and field in p:
            raise LibraryError(
                "slot.params." + field,
                "absent for round end",
                p[field],
                ["omit " + field],
            )
    lo, hi = _span(p)
    if hi <= lo:
        raise LibraryError(
            "slot.params.ends",
            "positive straight sidewall length",
            (lo, hi),
            ["span_end > span_start"],
        )
    bottom = p["width"] - 2 * p["depth"] * _slope(p)
    # Only absorb roundoff at an exact mathematical apex, not negative dimensions.
    if bottom < -1e-12 * max(p["width"], 2 * p["depth"] * _slope(p)):
        raise LibraryError(
            "slot.params.section.v.angle",
            "width-2*depth*tan(angle/2) >= 0",
            p["section"],
            ["reduce depth or angle", "increase width"],
        )
    return p


def _bottom(p):
    value = p["width"] - 2 * p["depth"] * _slope(p)
    return 0 if abs(value) <= 1e-12 * p["width"] else value


def ports(p):
    p = validate(p)
    lo, hi = _span(p)
    h = p["depth"]
    r = p["width"] / 2
    b = _bottom(p) / 2
    t = _slope(p)
    out = {"axis": Axis((0, 0, 0), (1, 0, 0))}
    for name, sign, u in [("side_left", -1, (1, 0, 0)), ("side_right", 1, (-1, 0, 0))]:
        normal = unit((0, -sign, -t))
        out[name] = Plane(
            ((lo + hi) / 2, sign * (r + b) / 2, h / 2), normal, u, cross(normal, u)
        )
    if b > 0:
        out["floor"] = Plane(((lo + hi) / 2, 0, h), (0, 0, -1), (1, 0, 0), (0, -1, 0))
    for name, x in [("start", lo), ("end", hi)]:
        if p["ends"][name] == "round":
            out[name] = (
                CylFace((x, 0, 0), (0, 0, 1), r, 0, h, False)
                if not t
                else ConeFace((x, 0, 0), (0, 0, 1), r, b, 0, h, False)
            )
    return out


def bbox(p):
    p = validate(p)
    lo, hi = _span(p)
    r = p["width"] / 2
    return (lo - (r if p["ends"]["start"] == "round" else 0), -r, 0), (
        hi + (r if p["ends"]["end"] == "round" else 0),
        r,
        p["depth"],
    )


@cad_boundary("slot")
def make_with_ports(p):
    p = validate(p)
    lo, hi = _span(p)
    r = p["width"] / 2
    b = _bottom(p) / 2
    h = p["depth"]
    import cadquery as cq
    from OCP.BRepPrimAPI import (
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeBox,
    )
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Fuse
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir

    v = lambda y, z: cq.Vector(lo, y, z)
    edges = {
        InternalFace("entry_cap"): cq.Edge.makeLine(v(-r, 0), v(r, 0)),
        "side_right": cq.Edge.makeLine(v(r, 0), v(b, h)),
    }
    if b:
        edges["floor"] = cq.Edge.makeLine(v(b, h), v(-b, h))
    edges["side_left"] = cq.Edge.makeLine(v(-b, h), v(-r, 0))
    body, faces = profile_prism(
        edges,
        hi - lo,
        direction=(1, 0, 0),
        cap_ports=(InternalFace("extent_start"), InternalFace("extent_end")),
    )
    for name, x, side in [("start", lo, -1), ("end", hi, 1)]:
        if p["ends"][name] != "round":
            continue
        axis = gp_Ax2(gp_Pnt(x, 0, 0), gp_Dir(0, 0, 1))
        maker = (
            BRepPrimAPI_MakeCylinder(axis, r, h, 2 * math.pi)
            if not _slope(p)
            else BRepPrimAPI_MakeCone(axis, r, b, h, 2 * math.pi)
        )
        cap = cq.Shape.cast(maker.Shape())
        primitive = maker.Cylinder() if not _slope(p) else maker.Cone()
        cap_faces = {
            name: (cq.Face(primitive.LateralFace()),),
            InternalFace("entry_cap"): (cq.Face(primitive.BottomFace()),),
        }
        if b:
            cap_faces["floor"] = (cq.Face(primitive.TopFace()),)
        half = BRepPrimAPI_MakeBox(gp_Pnt(x - r if side < 0 else x, -r, 0), r, 2 * r, h)
        half_faces = {
            InternalFace("join_plane"): tuple(cq.Shape.cast(half.Shape()).Faces())
        }
        clipped = BRepAlgoAPI_Common(cap.wrapped, half.Shape())
        clipped.Build()
        cap = cq.Shape.cast(clipped.Shape())
        cap_faces = inherited_ports(cap, clipped, cap_faces, half_faces)
        fused = BRepAlgoAPI_Fuse(body.wrapped, cap.wrapped)
        fused.Build()
        body = cq.Shape.cast(fused.Shape())
        faces = inherited_ports(body, fused, faces, cap_faces)
    # Same domain simplification as CadQuery.clean, retaining its history.
    clean = ShapeUpgrade_UnifySameDomain(body.wrapped, True, True, True)
    clean.AllowInternalEdges(False)
    clean.Build()
    body = cq.Shape.cast(clean.Shape())
    return body, inherited_ports(body, clean.History(), faces)


def make(p):
    return make_with_ports(p)[0]


def validate_result(tracked, feature, instance):
    """Post-cut guard on native-history faces, never unrelated coplanar faces.

    The production dispatcher must invoke this after cutting and before commit.
    M3 verifies this hook; dispatcher integration belongs to M4.
    """
    for port in ("side_left", "side_right"):
        source = Origin(feature, instance, port)
        if not any(
            source in rec.sources and rec.face.Area() > 0 for rec in tracked.faces
        ):
            raise LibraryError(
                f"{feature}[{instance}].{port}",
                "surviving slot sidewall; use step if a side is open",
                None,
                ["step"],
            )
