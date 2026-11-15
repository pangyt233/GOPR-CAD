"""Pure-Python vectors, frames and port geometry.

Everything here is CAD-kernel free so that contract/graph validation and
parameter resolution run anywhere; only kernels and B-rep checks need CadQuery.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

EPS = 1e-9
DIRS = {
    "+X": (1.0, 0.0, 0.0), "-X": (-1.0, 0.0, 0.0),
    "+Y": (0.0, 1.0, 0.0), "-Y": (0.0, -1.0, 0.0),
    "+Z": (0.0, 0.0, 1.0), "-Z": (0.0, 0.0, -1.0),
}


def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def norm(a): return math.sqrt(dot(a, a))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def unit(a):
    n = norm(a)
    if n < EPS:
        raise ValueError("zero-length direction")
    return (a[0] / n, a[1] / n, a[2] / n)


def clean(a, nd=9):
    """Round away float noise so views stay readable (-0.0 -> 0.0)."""
    return tuple(round(v, nd) + 0.0 for v in a)


def parallel(a, b, tol=1e-6):
    return norm(cross(unit(a), unit(b))) < tol


def perpendicular(a, b, tol=1e-6):
    return abs(dot(unit(a), unit(b))) < tol


def rotate(v, axis, deg):
    """Rodrigues rotation of v about unit axis (right-hand rule)."""
    k = unit(axis)
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    return add(add(mul(v, c), mul(cross(k, v), s)), mul(k, dot(k, v) * (1 - c)))


def default_x(z):
    """Deterministic x reference perpendicular to z (world +X unless parallel)."""
    for cand in ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)):
        if not parallel(cand, z):
            return unit(sub(cand, mul(z, dot(cand, z))))
    raise ValueError("cannot build x reference")


def dir_name(v):
    for k, d in DIRS.items():
        if norm(sub(d, v)) < 1e-9:
            return k
    return "[" + ",".join(fmt(c) for c in v) + "]"


def fmt(x):
    """Compact number formatting for agent views."""
    if isinstance(x, bool):
        return str(x).lower()
    if isinstance(x, (int, float)):
        r = round(float(x), 4)
        return str(int(r)) if r == int(r) else ("%.4f" % r).rstrip("0").rstrip(".")
    if isinstance(x, (list, tuple)):
        return "[" + ",".join(fmt(v) for v in x) + "]"
    return str(x)


@dataclass(frozen=True)
class Frame:
    origin: tuple
    z: tuple
    x: tuple

    @property
    def y(self):
        return cross(self.z, self.x)

    def point(self, p):
        return add(self.origin, add(add(mul(self.x, p[0]), mul(self.y, p[1])), mul(self.z, p[2])))

    def vector(self, v):
        return add(add(mul(self.x, v[0]), mul(self.y, v[1])), mul(self.z, v[2]))

    @staticmethod
    def world():
        return Frame((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0))


# ---------------------------------------------------------------- ports ----
@dataclass(frozen=True)
class Plane:
    origin: tuple
    normal: tuple   # outward from the material of the owning feature
    u: tuple        # in-plane reference axes used by `center`
    v: tuple
    kind: str = "plane"

    def moved(self, f: Frame):
        return Plane(f.point(self.origin), f.vector(self.normal), f.vector(self.u), f.vector(self.v))

    def describe(self):
        return f"plane @{fmt(clean(self.origin))} n={dir_name(clean(self.normal))} u={dir_name(clean(self.u))} v={dir_name(clean(self.v))}"


@dataclass(frozen=True)
class Axis:
    origin: tuple
    dir: tuple
    kind: str = "axis"

    def moved(self, f: Frame):
        return Axis(f.point(self.origin), f.vector(self.dir))

    def describe(self):
        return f"axis @{fmt(clean(self.origin))} dir={dir_name(clean(self.dir))}"


@dataclass(frozen=True)
class CylFace:
    origin: tuple   # axis point at station 0
    dir: tuple      # axis direction (stations grow along it)
    radius: float
    t0: float
    t1: float
    convex: bool    # True: outer surface of material (shaft); False: bore wall
    kind: str = "cylface"

    def moved(self, f: Frame):
        return CylFace(f.point(self.origin), f.vector(self.dir), self.radius, self.t0, self.t1, self.convex)

    def describe(self):
        side = "outer" if self.convex else "bore"
        return f"{side} cylinder d={fmt(2 * self.radius)} axis @{fmt(clean(self.origin))} dir={dir_name(clean(self.dir))} station {fmt(self.t0)}..{fmt(self.t1)}"


@dataclass(frozen=True)
class EdgeSet:
    """Analytic description of edges: ('circle', center, normal, r) | ('segment', a, b)."""
    items: tuple
    kind: str = "edges"

    def moved(self, f: Frame):
        out = []
        for it in self.items:
            if it[0] == "circle":
                out.append(("circle", f.point(it[1]), f.vector(it[2]), it[3]))
            else:
                out.append(("segment", f.point(it[1]), f.point(it[2])))
        return EdgeSet(tuple(out))

    def describe(self):
        kinds = {it[0] for it in self.items}
        return f"{len(self.items)} edge(s) ({'/'.join(sorted(kinds))})"


PORT_TYPES = {"plane": Plane, "axis": Axis, "cylface": CylFace, "edges": EdgeSet}


def bbox_corners(lo, hi):
    return [(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]


def world_bbox(lo, hi, frame: Frame):
    pts = [frame.point(c) for c in bbox_corners(lo, hi)]
    return (tuple(min(p[i] for p in pts) for i in range(3)), tuple(max(p[i] for p in pts) for i in range(3)))


def intersect_line_plane(line: Axis, plane: Plane):
    den = dot(line.dir, plane.normal)
    if abs(den) < 1e-9:
        raise ValueError("axis is parallel to the face")
    t = dot(sub(plane.origin, line.origin), plane.normal) / den
    return add(line.origin, mul(line.dir, t))


def project_to_line(p, line: Axis):
    d = unit(line.dir)
    return add(line.origin, mul(d, dot(sub(p, line.origin), d)))


@dataclass
class Placement:
    """Instance transforms applied after a node's own frame (patterns)."""
    rotations: list = field(default_factory=list)   # (point, dir, deg)
    moves: list = field(default_factory=list)       # vector

    def count(self):
        return 1 + len(self.rotations) + len(self.moves)
