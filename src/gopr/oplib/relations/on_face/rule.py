"""Plane placement primitives; current-face/domain admission is caller-owned.

These functions consume resolved geometry, never select a host or a reference.
Physical boundary distances are solved separately from whole-feature admission.
"""

from math import cos, sin, radians, isfinite
from ....vec import Plane, add, sub, mul, dot
from ...errors import LibraryError
from ...types import Isometry
from ..coaxial.rule import position as coaxial_position
from .._geometry import native_boundary


def datum_position(plane, references, offsets, path="on_face.at"):
    """Signed distances from two reference planes on the placement datum.

    Solve in the datum's own u/v basis. Positive distance is on the reference
    plane's normal side, irrespective of the target or reference orientation.
    """
    if len(references) != 2 or any(not isinstance(p, Plane) for p in references):
        raise LibraryError(path + ".from", "two resolved plane ports", references)
    if len(offsets) != 2 or any(
        isinstance(d, bool) or not isinstance(d, (int, float)) or not isfinite(d)
        for d in offsets
    ):
        raise LibraryError(path + ".offset", "two finite signed distances", offsets)
    rows = [(dot(p.normal, plane.u), dot(p.normal, plane.v)) for p in references]
    rhs = [
        distance + dot(p.normal, sub(p.origin, plane.origin))
        for p, distance in zip(references, offsets)
    ]
    (a, b), (c, d) = rows
    determinant = a * d - b * c
    if abs(determinant) < 1e-9:
        raise LibraryError(
            path + ".from",
            "two nonparallel intersection lines on the datum",
            rows,
            ["different reference planes"],
        )
    u, v = (
        (rhs[0] * d - b * rhs[1]) / determinant,
        (a * rhs[1] - rhs[0] * c) / determinant,
    )
    return add(plane.origin, add(mul(plane.u, u), mul(plane.v, v)))


@native_boundary("on_face.at.from")
def boundary_position(port, edges, distances, path="on_face.at"):
    """Edge distances on a current physical plane, positive into its region.

    Each edge's material side is established locally on the actual face union,
    not from the face centroid (which may lie in a hole) or a world-axis guess.
    The returned point is not proof that the feature's whole footprint fits.
    """
    import cadquery as cq
    from ..edges.rule import boundary

    if port.role != "surface" or not isinstance(port.geometry, Plane) or not port.faces:
        raise LibraryError(path + ".from", "current physical plane port", port.role)
    if (
        len(edges) != 2
        or len(distances) != 2
        or any(
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not isfinite(v)
            or v < 0
            for v in distances
        )
    ):
        raise LibraryError(
            path, "two boundary lines and two nonnegative edge distances", distances
        )
    plane = port.geometry
    all_edges = boundary(port.faces)

    def contains(point, tolerance=1e-7):
        vertex = cq.Vertex.makeVertex(*point)
        return any(face.distance(vertex) <= tolerance for face in port.faces)

    rows = []
    rhs = []
    for i, (edge, distance) in enumerate(zip(edges, distances)):
        if edge.geomType() != "LINE" or not any(
            edge.isSame(other) for other in all_edges
        ):
            raise LibraryError(
                f"{path}.from[{i}]",
                "current straight boundary edge of the placement face",
                "foreign or curved edge",
            )
        tangent = edge.tangentAt(0.5).toTuple()
        mid = edge.Center().toTuple()
        du, dv = dot(tangent, plane.u), dot(tangent, plane.v)
        length = (du * du + dv * dv) ** 0.5
        a, b = -dv / length, du / length
        normal = add(mul(plane.u, a), mul(plane.v, b))
        vertex = cq.Vertex.makeVertex(*mid)
        clearance = min(
            [
                edge.Length(),
                *[
                    other.distance(vertex)
                    for other in all_edges
                    if not edge.isSame(other)
                ],
            ]
        )
        probe = min(edge.Length() / 100, clearance / 4)
        if probe <= 1e-6:
            raise LibraryError(
                f"{path}.from[{i}]",
                "resolvable material side at the selected edge",
                probe,
            )
        sides = [contains(add(mid, mul(normal, s * probe))) for s in (1, -1)]
        if sides == [True, False]:
            sign = 1
        elif sides == [False, True]:
            sign = -1
        else:
            raise LibraryError(
                f"{path}.from[{i}]",
                "one unambiguous inward side of current boundary",
                sides,
            )
        a, b = a * sign, b * sign
        rows.append((a, b))
        local = sub(mid, plane.origin)
        rhs.append(a * dot(local, plane.u) + b * dot(local, plane.v) + distance)
    (a, b), (c, d) = rows
    det = a * d - b * c
    if abs(det) < 1e-9:
        raise LibraryError(path + ".from", "two nonparallel boundary lines", rows)
    u, v = (rhs[0] * d - b * rhs[1]) / det, (a * rhs[1] - rhs[0] * c) / det
    point = add(plane.origin, add(mul(plane.u, u), mul(plane.v, v)))
    # Do not require the center itself to contain material: enlarging an
    # existing opening is legitimate. Whole-tool contact belongs to admission.
    return point


def frame(
    plane,
    *,
    effect,
    role,
    at=None,
    axis=None,
    references=None,
    angle=0,
    flip=False,
    symmetric=False,
    span=None,
    path="on_face",
):
    """Return the intrinsic frame, preserving a mirrored host's handedness.

    For symmetric placement span is the already resolved positive axial size;
    no parameter is inferred here. Non-symmetric frames start on the plane.
    The caller must still check surviving physical faces and material contact.
    """
    if not isinstance(plane, Plane):
        raise LibraryError(
            path + ".face",
            "resolved plane port",
            getattr(plane, "kind", None),
            ["plane"],
        )
    if effect not in ("add", "cut") or role not in ("surface", "datum"):
        raise LibraryError(
            path + ".face", "add/cut on a surface/datum plane", [effect, role]
        )
    # Validates both mirrored and ordinary port bases without rebuilding v
    # from a cross product, which would discard a reflection.
    basis = Isometry(plane.origin, plane.u, plane.v, plane.normal)
    if (
        isinstance(angle, bool)
        or not isinstance(angle, (int, float))
        or not isfinite(angle)
    ):
        raise LibraryError(path + ".angle", "finite angle in degrees", angle)
    if not isinstance(flip, bool) or not isinstance(symmetric, bool):
        raise LibraryError(path, "boolean flip and symmetric", [flip, symmetric])
    if flip and effect != "add":
        raise LibraryError(
            path + ".flip", "flip only for additive growth", effect, ["false"]
        )
    if symmetric and (role != "datum" or effect != "add"):
        raise LibraryError(
            path + ".symmetric",
            "only additive features on datum planes",
            [role, effect],
        )
    if axis is not None:
        if at is not None or references is not None:
            raise LibraryError(
                path + ".at",
                "omit at when coaxial determines position",
                at,
                ["coaxial only", "at only"],
            )
        origin = coaxial_position(plane, axis, path + ".coaxial.axis")
    elif isinstance(at, dict):
        if role != "datum":
            raise LibraryError(
                path + ".at",
                "physical-boundary offsets require the boundary-edge rule",
                at,
            )
        if set(at) != {"from", "offset"} or references is None:
            raise LibraryError(
                path + ".at",
                "from/offset and the two explicitly resolved reference planes",
                at,
            )
        origin = datum_position(plane, references, at["offset"], path + ".at")
    else:
        if references is not None:
            raise LibraryError(
                path + ".at", "from/offset when using reference planes", at
            )
        at = [0, 0] if at is None else at
        if (
            not isinstance(at, (tuple, list))
            or len(at) != 2
            or any(
                isinstance(v, bool)
                or not isinstance(v, (int, float))
                or not isfinite(v)
                for v in at
            )
        ):
            raise LibraryError(path + ".at", "two finite in-plane coordinates", at)
        origin = add(plane.origin, add(mul(plane.u, at[0]), mul(plane.v, at[1])))
    # Angle is expressed in the host's u/v coordinates, so its interpretation
    # follows a mirrored host rather than silently reverting to world chirality.
    a = radians(angle)
    x = add(mul(basis.x, cos(a)), mul(basis.y, sin(a)))
    y = add(mul(basis.x, -sin(a)), mul(basis.y, cos(a)))
    sign = -1 if effect == "cut" else 1
    if effect == "add" and flip:
        sign = -sign
    z = mul(basis.z, sign)
    y = mul(y, sign)
    if symmetric:
        if (
            isinstance(span, bool)
            or not isinstance(span, (int, float))
            or not isfinite(span)
            or span <= 0
        ):
            raise LibraryError(
                path + ".symmetric.span", "resolved positive axial size", span
            )
        origin = sub(origin, mul(z, span / 2))
    return Isometry(origin, x, y, z)
