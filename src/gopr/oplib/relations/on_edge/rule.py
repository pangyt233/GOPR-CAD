"""Ordered physical support faces for a step or an orthogonal stiffener."""

from ....vec import add, mul, cross, dot, norm
from ...errors import LibraryError
from ...types import Isometry
from ..edges.rule import between
from .._geometry import native_boundary


@native_boundary("on_edge")
def placement(first, second, current, *, effect, at="middle", path="on_edge"):
    """Z comes from face1, X from face2; native edge orientation is irrelevant."""
    import cadquery as cq

    if any(p.role != "surface" or p.geometry.kind != "plane" for p in (first, second)):
        raise LibraryError(
            path + ".edge",
            "two current physical plane ports",
            [first.role, second.role],
        )
    n1, n2 = first.geometry.normal, second.geometry.normal
    if abs(dot(n1, n2)) > 1e-6:
        raise LibraryError(path + ".edge", "perpendicular support planes", [n1, n2])
    edges = between(first.faces, second.faces, path + ".edge.between")
    if len(edges) != 1 or edges[0].geomType() != "LINE":
        raise LibraryError(
            path + ".edge",
            "one unambiguous finite straight shared edge",
            len(edges),
            ["explicit adjacent plane ports"],
        )
    edge = edges[0]
    sign = -1 if effect == "cut" else 1
    x, z = mul(n2, sign), mul(n1, sign)
    y = cross(z, x)
    if norm(cross(y, edge.tangentAt(0.5).toTuple())) > 1e-6:
        raise LibraryError(path + ".edge", "shared edge parallel to Z cross X", None)
    offset = 0 if at == "middle" else at
    point = add(edge.Center().toTuple(), mul(y, offset))
    if edge.distance(cq.Vertex.makeVertex(*point)) > 0.001:
        raise LibraryError(
            path + ".at",
            "position on the current finite edge",
            at,
            [f"{-edge.Length() / 2} <= at <= {edge.Length() / 2}", "middle"],
        )
    # Classify the actual local material quadrant, not merely normal types.
    # Bound the probe by nearby topology; never jump across a thin wall.
    mid = edge.Center().toTuple()
    vertex = cq.Vertex.makeVertex(*mid)
    clearances = [
        e.distance(vertex)
        for f in (first, second)
        for face in f.faces
        for e in face.Edges()
        if not e.isSame(edge)
    ]
    positive = [d for d in clearances if d > 1e-7]
    epsilon = min([edge.Length() / 1000, *[d / 100 for d in positive]])
    if epsilon <= 1e-6:
        raise LibraryError(path + ".edge", "resolvable material corner", epsilon)
    solids = current.shape.Solids()
    occupied = [
        any(
            s.isInside(
                cq.Vector(*add(mid, add(mul(x, a * epsilon), mul(z, b * epsilon)))),
                1e-7,
            )
            for s in solids
        )
        for a, b in ((1, 1), (1, -1), (-1, 1), (-1, -1))
    ]
    expected = (
        [True, False, False, False] if effect == "cut" else [False, True, True, True]
    )
    if occupied != expected:
        raise LibraryError(
            path + ".edge",
            "convex material corner for step or concave empty corner for rib",
            occupied,
            ["step on a convex edge", "rib inside a concave corner"],
        )
    return Isometry(point, x, y, z), edge.Length()
