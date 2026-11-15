"""Intersection for a coaxial feature placed on a plane, without CAD imports."""

from ....vec import Plane, Axis, dot, cross, norm, sub, add, mul, unit
from ...errors import LibraryError


def position(plane, axis, path="coaxial.axis"):
    if not isinstance(plane, Plane) or not isinstance(axis, Axis):
        raise LibraryError(
            path,
            "plane placement and axis port",
            [getattr(plane, "kind", None), getattr(axis, "kind", None)],
        )
    n, d = unit(plane.normal), unit(axis.dir)
    if norm(cross(n, d)) > 1e-6:
        raise LibraryError(
            path,
            "axis parallel to the feature direction (plane normal)",
            axis.dir,
            ["parallel axis", "different placement plane"],
        )
    t = dot(sub(plane.origin, axis.origin), n) / dot(d, n)
    return add(axis.origin, mul(d, t))
