"""Polar replicas of an explicitly placed seed; no native seam conventions."""

from math import radians, cos, sin
from ....vec import add, sub, mul, dot, cross
from ...types import Isometry
from .._common import parameters


def angles(p):
    p = parameters("pattern_polar", p)
    n = p["count"]
    span = p["span"]
    start = p["start_angle"]
    step = 0 if n == 1 else span / (n if span == 360 else n - 1)
    return tuple(start + i * step for i in range(n))


def instances(seed, axis, p, *, handedness=1):
    """Rotate full poses about the issued axis, including intrinsic orientation.

    The seed is at the chosen placement angle. Pattern angles are rotations
    of that seed; the reflected host's handedness is retained, not repaired.
    """
    result = []
    for degree in angles(p):
        a = radians(degree * handedness)
        c, s = cos(a), sin(a)
        d = axis.dir

        def rotate(v):
            return add(add(mul(v, c), mul(cross(d, v), s)), mul(d, dot(d, v) * (1 - c)))

        result.append(
            Isometry(
                add(axis.origin, rotate(sub(seed.origin, axis.origin))),
                rotate(seed.x),
                rotate(seed.y),
                rotate(seed.z),
            )
        )
    return tuple(result)
