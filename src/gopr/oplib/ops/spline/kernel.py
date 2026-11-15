"""Rectangular splines as disconnected, exact annular sector cutters."""

import math
from gopr.vec import Axis, Plane, CylFace, cross
from ...errors import LibraryError
from .._common import parameters, cad_boundary, profile_prism, InternalFace


def _radii(p):
    return (
        (p["d"] / 2, p["host_d"] / 2)
        if p["side"] == "external"
        else (p["host_d"] / 2, p["D"] / 2)
    )


def validate(p):
    p = parameters("spline", p)
    needed = "d" if p["side"] == "external" else "D"
    unused = "D" if needed == "d" else "d"
    if needed not in p:
        raise LibraryError("spline.params." + needed, "required " + needed, None)
    if unused in p:
        raise LibraryError(
            "spline.params." + unused,
            "host-derived, not an input",
            p[unused],
            ["omit " + unused],
        )
    r, R = _radii(p)
    if r >= R:
        raise LibraryError("spline.params." + needed, "d < D", (2 * r, 2 * R))
    limit = 2 * r * math.sin(math.pi / p["n"])
    if p["b"] >= limit:
        raise LibraryError(
            "spline.params.b", "b < d*sin(pi/n)", p["b"], [f"b < {limit}"]
        )
    return p


def _arcs(p):
    r, R = _radii(p)
    a, b = math.asin(p["b"] / (2 * r)), math.asin(p["b"] / (2 * R))
    step = 2 * math.pi / p["n"]
    for i in range(p["n"]):
        if p["side"] == "external":
            yield (
                r,
                R,
                i * step + a,
                (i + 1) * step - a,
                i * step + b,
                (i + 1) * step - b,
            )
        else:
            theta = (i + 0.5) * step
            yield r, R, theta - a, theta + a, theta - b, theta + b


def ports(p):
    p = validate(p)
    r, R = _radii(p)
    h = p["length"]
    external = p["side"] == "external"
    out = {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "root": CylFace((0, 0, 0), (0, 0, 1), r if external else R, 0, h, external),
        "start": Plane((0, 0, 0), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "end": Plane((0, 0, h), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
    }
    for i in range(p["n"]):
        angle = (i + (0 if external else 0.5)) * 2 * math.pi / p["n"]
        c, s = math.cos(angle), math.sin(angle)
        radial = (c, s, 0)
        tangent = (-s, c, 0)
        for name, sign in [("plus", 1), ("minus", -1)]:
            normal = tuple(v * sign * (1 if external else -1) for v in tangent)
            midpoint = (
                math.sqrt(r * r - (p["b"] / 2) ** 2)
                + math.sqrt(R * R - (p["b"] / 2) ** 2)
            ) / 2
            origin = (
                midpoint * c + sign * p["b"] / 2 * tangent[0],
                midpoint * s + sign * p["b"] / 2 * tangent[1],
                h / 2,
            )
            out[f"flank{i}_{name}"] = Plane(
                origin, normal, radial, cross(normal, radial)
            )
    return out


def bbox(p):
    p = validate(p)
    points = []
    for r, R, a, b, c, d in _arcs(p):
        for radius, start, end in [(r, a, b), (R, c, d)]:
            angles = [start, end] + [
                i * math.pi / 2
                for i in range(
                    math.ceil(start / (math.pi / 2)),
                    math.floor(end / (math.pi / 2)) + 1,
                )
            ]
            points.extend((radius * math.cos(t), radius * math.sin(t)) for t in angles)
    return (min(x for x, y in points), min(y for x, y in points), 0), (
        max(x for x, y in points),
        max(y for x, y in points),
        p["length"],
    )


@cad_boundary("spline")
def make_with_ports(p):
    p = validate(p)
    import cadquery as cq

    def point(radius, angle):
        return cq.Vector(radius * math.cos(angle), radius * math.sin(angle), 0)

    pieces = []
    faces = {}
    external = p["side"] == "external"
    for i, (r, R, a, b, c, d) in enumerate(_arcs(p)):
        ia, ib, oa, ob = point(r, a), point(r, b), point(R, c), point(R, d)
        edges = {
            f"flank{i}_plus" if external else f"flank{i}_minus": cq.Edge.makeLine(
                ia, oa
            ),
            InternalFace("host_boundary")
            if external
            else "root": cq.Edge.makeThreePointArc(oa, point(R, (c + d) / 2), ob),
            f"flank{(i + 1) % p['n']}_minus"
            if external
            else f"flank{i}_plus": cq.Edge.makeLine(ob, ib),
            "root"
            if external
            else InternalFace("host_boundary"): cq.Edge.makeThreePointArc(
                ib, point(r, (a + b) / 2), ia
            ),
        }
        piece, mapping = profile_prism(edges, p["length"], cap_ports=("start", "end"))
        pieces.append(piece)
        for name, items in mapping.items():
            faces.setdefault(name, []).extend(items)
    return cq.Compound.makeCompound(pieces), {
        name: tuple(items) for name, items in faces.items()
    }


def make(p):
    return make_with_ports(p)[0]
