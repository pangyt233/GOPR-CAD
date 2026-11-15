"""External involute spur gear, generated from explicit engineering inputs.

Tip/root circles are exact arcs; involute flanks use a tolerance-bounded native
interpolant. No rack, internal teeth, helix or manufacturing root fillet is
introduced. Small tooth counts receive no undercut compensation.
"""

import math
from gopr.vec import Plane, Axis, CylFace
from gopr.oplib.errors import LibraryError
from gopr.oplib.ops._common import cad_boundary, profile_prism, InternalFace
from .._common import parameters


def dimensions(p):
    m, z = p["module"], p["tooth_count"]
    return {"d": m * z, "da": m * (z + 2), "df": m * (z - 2.5)}


def validate(raw):
    p = parameters("gear", raw)
    for key, value in dimensions(p).items():
        if key in p and not math.isclose(p[key], value, rel_tol=1e-12, abs_tol=1e-12):
            raise LibraryError(
                "gear.derived." + key,
                "deterministic value from module and tooth_count",
                p[key],
            )
        p[key] = value
    r = p["d"] / 2
    rb = r * math.cos(math.radians(p["pressure_angle"]))
    ra = p["da"] / 2
    half = math.pi / (2 * p["tooth_count"]) + _inv(r, rb) - _inv(ra, rb)
    if half <= 0:
        raise LibraryError(
            "gear.params.pressure_angle",
            "nonintersecting positive tooth thickness at the tip circle",
            p["pressure_angle"],
        )
    return p


def _inv(radius, base):
    t = math.sqrt(max(0, (radius / base) ** 2 - 1))
    return t - math.atan(t)


def _geometry(p):
    r = p["d"] / 2
    rb = r * math.cos(math.radians(p["pressure_angle"]))
    rf, ra = p["df"] / 2, p["da"] / 2
    hb = math.pi / (2 * p["tooth_count"]) + _inv(r, rb)
    lower = max(rb, rf)
    ta = math.sqrt((ra / rb) ** 2 - 1)
    tf = math.sqrt(max(0, (lower / rb) ** 2 - 1))
    return rb, rf, ra, hb, tf, ta


def _point(radius, angle):
    return (radius * math.cos(angle), radius * math.sin(angle), 0)


def _flank(rb, offset, sign, t):
    radius = rb * math.sqrt(1 + t * t)
    angle = offset + sign * (t - math.atan(t))
    return _point(radius, angle)


def ports(raw):
    p = validate(raw)
    h = p["face_width"]
    return {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "top": Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "bottom": Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "tip": CylFace((0, 0, 0), (0, 0, 1), p["da"] / 2, 0, h, True),
        "root": CylFace((0, 0, 0), (0, 0, 1), p["df"] / 2, 0, h, True),
    }


def bbox(raw):
    p = validate(raw)
    rb, rf, ra, hb, tf, ta = _geometry(p)
    points = []
    step = 2 * math.pi / p["tooth_count"]

    def arc(radius, start, end):
        angles = [start, end] + [
            k * math.pi / 2
            for k in range(
                math.ceil(start / (math.pi / 2)), math.floor(end / (math.pi / 2)) + 1
            )
        ]
        points.extend(_point(radius, a) for a in angles)

    for i in range(p["tooth_count"]):
        center = i * step
        hroot = hb - (tf - math.atan(tf))
        htip = hb - (ta - math.atan(ta))
        arc(ra, center - htip, center + htip)
        arc(rf, center + hroot, center + step - hroot)
        for side in (-1, 1):
            offset = center + side * hb
            sign = -side
            critical = [tf, ta]
            for k in range(-4, 9):
                t = sign * (k * math.pi / 2 - offset)
                if tf < t < ta:
                    critical.append(t)
            points.extend(_flank(rb, offset, sign, t) for t in critical)
            points.append(_point(rf, center + side * hroot))
    return (min(x[0] for x in points), min(x[1] for x in points), 0), (
        max(x[0] for x in points),
        max(x[1] for x in points),
        p["face_width"],
    )


@cad_boundary("gear")
def make_with_ports(raw):
    p = validate(raw)
    rb, rf, ra, hb, tf, ta = _geometry(p)
    import cadquery as cq

    edges = {}
    step = 2 * math.pi / p["tooth_count"]
    tip_edges = []
    root_edges = []

    def vec(v):
        return cq.Vector(*v)

    def arc(radius, start, end):
        return cq.Edge.makeThreePointArc(
            vec(_point(radius, start)),
            vec(_point(radius, (start + end) / 2)),
            vec(_point(radius, end)),
        )

    # Fixed geometric interpolation tolerance, independent of task data.
    for i in range(p["tooth_count"]):
        center = i * step
        hroot = hb - (tf - math.atan(tf))
        htip = hb - (ta - math.atan(ta))
        if rf < rb:
            edges[InternalFace(f"root_join_{i}_left")] = cq.Edge.makeLine(
                vec(_point(rf, center - hroot)), vec(_flank(rb, center - hb, 1, tf))
            )
        ts = [tf + (ta - tf) * j / 64 for j in range(65)]
        edges[InternalFace(f"involute_{i}_left")] = cq.Edge.makeSpline(
            [vec(_flank(rb, center - hb, 1, t)) for t in ts], tol=1e-8
        )
        tip_key = InternalFace(f"tip_segment_{i}")
        edges[tip_key] = arc(ra, center - htip, center + htip)
        tip_edges.append(tip_key)
        edges[InternalFace(f"involute_{i}_right")] = cq.Edge.makeSpline(
            [vec(_flank(rb, center + hb, -1, t)) for t in reversed(ts)], tol=1e-8
        )
        if rf < rb:
            edges[InternalFace(f"root_join_{i}_right")] = cq.Edge.makeLine(
                vec(_flank(rb, center + hb, -1, tf)), vec(_point(rf, center + hroot))
            )
        root_key = InternalFace(f"root_segment_{i}")
        edges[root_key] = arc(rf, center + hroot, center + step - hroot)
        root_edges.append(root_key)
    shape, mapping = profile_prism(edges, p["face_width"])
    mapping["tip"] = tuple(face for key in tip_edges for face in mapping.pop(key))
    mapping["root"] = tuple(face for key in root_edges for face in mapping.pop(key))
    if not shape.isValid() or len(shape.Solids()) != 1:
        raise LibraryError(
            "gear.profile",
            "one valid external involute gear",
            {"valid": shape.isValid(), "solids": len(shape.Solids())},
        )
    return shape, mapping


def make(raw):
    return make_with_ports(raw)[0]
