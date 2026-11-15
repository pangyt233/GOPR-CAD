"""Helpers shared by op kernels. CadQuery is imported lazily inside functions."""
from __future__ import annotations

import math

TOOL_EPS = 0.01        # cut tools start this far outside the entry face
THROUGH_EXTRA = 0.02   # and run this far past the exit for through cuts


class KernelError(Exception):
    """Raised with an agent-readable message when parameters cannot form geometry."""


def require(cond, msg):
    if not cond:
        raise KernelError(msg)


def circle(center, normal, r):
    return ("circle", tuple(center), tuple(normal), float(r))


def rect_edges(hx, hy, z):
    c = [(-hx, -hy, z), (hx, -hy, z), (hx, hy, z), (-hx, hy, z)]
    return tuple(("segment", c[i], c[(i + 1) % 4]) for i in range(4))


def polygon_edges(pts2, z):
    return tuple(("segment", (a[0], a[1], z), (b[0], b[1], z)) for a, b in zip(pts2, pts2[1:] + pts2[:1]))


def regular_polygon(n, across_flats):
    r = across_flats / (2 * math.cos(math.pi / n))
    return [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def cut_length(p):
    return p["depth"] + (THROUGH_EXTRA if p.get("through") else 0.0) + TOOL_EPS


def polygon_area(pts):
    return 0.5 * sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(pts, pts[1:] + pts[:1]))


def segments_intersect(p1, p2, p3, p4):
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2, d3, d4 = orient(p3, p4, p1), orient(p3, p4, p2), orient(p1, p2, p3), orient(p1, p2, p4)
    return (d1 * d2 < 0) and (d3 * d4 < 0)


def check_simple_polygon(pts, what="profile"):
    n = len(pts)
    require(abs(polygon_area(pts)) > 1e-9, f"{what} encloses zero area")
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            require(not segments_intersect(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n]),
                    f"{what} edges {i}-{i + 1} and {j}-{(j + 1) % n} cross each other")


def polyline_wire(cq, pts3):
    edges = [cq.Edge.makeLine(cq.Vector(*a), cq.Vector(*b)) for a, b in zip(pts3, pts3[1:])]
    return cq.Wire.assembleEdges(edges)
