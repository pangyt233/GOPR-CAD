"""Analytic port geometry, independent of CAD and operation vocabulary."""

from dataclasses import dataclass
from math import isfinite
from ..vec import Plane, Axis, CylFace, EdgeSet, Frame, add, sub, mul, unit, dot, cross
from .errors import LibraryError


def _positive(value, path):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not isfinite(value)
        or value <= 0
    ):
        raise LibraryError(path, "finite number > 0", value)


def _vector(value, path):
    if (
        not isinstance(value, (tuple, list))
        or len(value) != 3
        or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v)
            for v in value
        )
    ):
        raise LibraryError(path, "three finite coordinates", value)
    return tuple(float(v) for v in value)


def _direction(value, path):
    value = _vector(value, path)
    try:
        return unit(value)
    except ValueError:
        raise LibraryError(path, "nonzero direction", value) from None


@dataclass(frozen=True)
class Isometry:
    """Explicit orthonormal basis, preserving reflections as well as rotations.

    Frame remains unchanged. Its derived y=cross(z,x) cannot represent a mirror;
    this basis stores y and offers the same point/vector protocol to all ports.
    """

    origin: tuple
    x: tuple
    y: tuple
    z: tuple

    def __post_init__(self):
        for key in ("origin", "x", "y", "z"):
            object.__setattr__(
                self, key, _vector(getattr(self, key), "isometry." + key)
            )
        axes = (self.x, self.y, self.z)
        if any(abs(dot(a, a) - 1) > 1e-8 for a in axes) or any(
            abs(dot(a, b)) > 1e-8
            for a, b in ((self.x, self.y), (self.x, self.z), (self.y, self.z))
        ):
            raise LibraryError(
                "isometry.axes", "orthonormal axes (rotation or reflection)", axes
            )

    @classmethod
    def from_frame(cls, frame):
        return cls(frame.origin, frame.x, frame.y, frame.z)

    def vector(self, v):
        return add(add(mul(self.x, v[0]), mul(self.y, v[1])), mul(self.z, v[2]))

    def point(self, p):
        return add(self.origin, self.vector(p))

    @property
    def handedness(self):
        return 1 if dot(cross(self.x, self.y), self.z) > 0 else -1

    def moved(self, parent):
        return Isometry(
            parent.point(self.origin),
            parent.vector(self.x),
            parent.vector(self.y),
            parent.vector(self.z),
        )

    def mirrored(self, plane):
        n = _direction(plane.normal, "isometry.mirror.normal")
        reflect = lambda v: sub(v, mul(n, 2 * dot(v, n)))
        origin = add(plane.origin, reflect(sub(self.origin, plane.origin)))
        return Isometry(origin, reflect(self.x), reflect(self.y), reflect(self.z))


@dataclass(frozen=True)
class ConeFace:
    origin: tuple
    dir: tuple
    r0: float
    r1: float
    t0: float
    t1: float
    convex: bool = True
    kind: str = "coneface"

    def __post_init__(self):
        object.__setattr__(self, "origin", _vector(self.origin, "coneface.origin"))
        object.__setattr__(self, "dir", _direction(self.dir, "coneface.dir"))
        for k in ("r0", "r1"):
            v = getattr(self, k)
            if (
                isinstance(v, bool)
                or not isinstance(v, (int, float))
                or not isfinite(v)
                or v < 0
            ):
                raise LibraryError(f"coneface.{k}", "finite radius >= 0", v)
        if self.r0 == self.r1:
            raise LibraryError(
                "coneface.r1",
                "radius different from r0; cylindrical surfaces use CylFace",
                self.r1,
            )
        if (
            not all(
                isinstance(t, (int, float)) and not isinstance(t, bool) and isfinite(t)
                for t in (self.t0, self.t1)
            )
            or self.t1 <= self.t0
        ):
            raise LibraryError(
                "coneface.interval", "finite t0 < t1", [self.t0, self.t1]
            )
        if not isinstance(self.convex, bool):
            raise LibraryError("coneface.convex", "boolean", self.convex, [True, False])

    def radius_at(self, t):
        if (
            not isinstance(t, (int, float))
            or isinstance(t, bool)
            or not isfinite(t)
            or not self.t0 <= t <= self.t1
        ):
            raise LibraryError(
                "coneface.station", f"{self.t0} <= station <= {self.t1}", t
            )
        return self.r0 + (self.r1 - self.r0) * (t - self.t0) / (self.t1 - self.t0)

    def moved(self, f):
        return ConeFace(
            f.point(self.origin),
            f.vector(self.dir),
            self.r0,
            self.r1,
            self.t0,
            self.t1,
            self.convex,
        )


@dataclass(frozen=True)
class SphereFace:
    center: tuple
    radius: float
    convex: bool = True
    kind: str = "sphereface"

    def __post_init__(self):
        object.__setattr__(self, "center", _vector(self.center, "sphereface.center"))
        _positive(self.radius, "sphereface.radius")
        if not isinstance(self.convex, bool):
            raise LibraryError(
                "sphereface.convex", "boolean", self.convex, [True, False]
            )

    def moved(self, f):
        return SphereFace(f.point(self.center), self.radius, self.convex)


@dataclass(frozen=True)
class TorusFace:
    origin: tuple
    dir: tuple
    major_radius: float
    minor_radius: float
    convex: bool = True
    kind: str = "torusface"

    def __post_init__(self):
        object.__setattr__(self, "origin", _vector(self.origin, "torusface.origin"))
        object.__setattr__(self, "dir", _direction(self.dir, "torusface.dir"))
        _positive(self.major_radius, "torusface.major_radius")
        _positive(self.minor_radius, "torusface.minor_radius")
        if self.major_radius <= self.minor_radius:
            raise LibraryError(
                "torusface.major_radius",
                "greater than minor_radius (non-self-intersecting ring torus)",
                self.major_radius,
            )
        if not isinstance(self.convex, bool):
            raise LibraryError(
                "torusface.convex", "boolean", self.convex, [True, False]
            )

    def moved(self, f):
        return TorusFace(
            f.point(self.origin),
            f.vector(self.dir),
            self.major_radius,
            self.minor_radius,
            self.convex,
        )


@dataclass(frozen=True)
class RevolvedCircleFace:
    """A trimmed circular arc revolved about an axis.

    major_radius is signed in the positive radial half-section. Unlike a ring
    torus, a shallow internal groove may have its circle center across the axis;
    OCC represents that valid trimmed surface as REVOLUTION, not TORUS.
    """

    origin: tuple
    dir: tuple
    major_radius: float
    minor_radius: float
    kind: str = "revolvedcircleface"

    def __post_init__(self):
        object.__setattr__(
            self, "origin", _vector(self.origin, "revolvedcircleface.origin")
        )
        object.__setattr__(self, "dir", _direction(self.dir, "revolvedcircleface.dir"))
        if (
            isinstance(self.major_radius, bool)
            or not isinstance(self.major_radius, (int, float))
            or not isfinite(self.major_radius)
        ):
            raise LibraryError(
                "revolvedcircleface.major_radius",
                "finite signed radial center",
                self.major_radius,
            )
        _positive(self.minor_radius, "revolvedcircleface.minor_radius")

    def moved(self, f):
        return RevolvedCircleFace(
            f.point(self.origin),
            f.vector(self.dir),
            self.major_radius,
            self.minor_radius,
        )


PORT_TYPES = {
    "plane": Plane,
    "axis": Axis,
    "cylface": CylFace,
    "edges": EdgeSet,
    "coneface": ConeFace,
    "sphereface": SphereFace,
    "torusface": TorusFace,
    "revolvedcircleface": RevolvedCircleFace,
}
