"""Exact line/circle intersection check of a planar rod's offset ribbon.

With bend radius greater than section radius, each local sweep is injective.
The two offset paths plus open-end caps bound its maximal planar section.
A non-adjacent boundary intersection detects global self-contact/overlap before
CAD construction; smaller out-of-plane sections lie inside this ribbon.
"""

import math
from ...errors import LibraryError


def _sub(a, b):
    return a[0] - b[0], a[1] - b[1]


def _add(a, b):
    return a[0] + b[0], a[1] + b[1]


def _mul(a, s):
    return a[0] * s, a[1] * s


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _distance(a, b):
    return math.hypot(*_sub(a, b))


def _xz(p):
    return p[0], p[2]


def _contains(curve, p, tol):
    a, b = curve["a"], curve["b"]
    if "center" not in curve:
        d = _sub(b, a)
        length = math.hypot(*d)
        return (
            abs(_cross(d, _sub(p, a))) <= tol * length
            and -tol * length <= _dot(_sub(p, a), d) <= length * length + tol * length
        )
    center, r, turn = curve["center"], curve["radius"], curve["turn"]
    if abs(_distance(center, p) - r) > tol:
        return False
    if abs(turn) >= 2 * math.pi - 1e-12:
        return True
    start = math.atan2(a[1] - center[1], a[0] - center[0])
    angle = math.atan2(p[1] - center[1], p[0] - center[0])
    advance = ((angle - start) * (1 if turn > 0 else -1)) % (2 * math.pi)
    return advance <= abs(turn) + tol / r or 2 * math.pi - advance <= tol / r


def _intersections(a, b, tol):
    ac, bc = "center" in a, "center" in b
    if not ac and not bc:
        u, v = _sub(a["b"], a["a"]), _sub(b["b"], b["a"])
        den = _cross(u, v)
        if abs(den) <= 1e-12 * math.hypot(*u) * math.hypot(*v):
            # Endpoint plus midpoint candidates distinguish overlap from a join.
            candidates = [a["a"], a["b"], b["a"], b["b"]]
            candidates += [
                _mul(_add(a["a"], a["b"]), 0.5),
                _mul(_add(b["a"], b["b"]), 0.5),
            ]
        else:
            candidates = [_add(a["a"], _mul(u, _cross(_sub(b["a"], a["a"]), v) / den))]
    elif ac and bc:
        delta = _sub(b["center"], a["center"])
        d = math.hypot(*delta)
        r, s = a["radius"], b["radius"]
        if d <= tol and abs(r - s) <= tol:
            candidates = [a["a"], a["b"], b["a"], b["b"]]
            for c in (a, b):
                theta = (
                    math.atan2(c["a"][1] - c["center"][1], c["a"][0] - c["center"][0])
                    + c["turn"] / 2
                )
                candidates.append(
                    _add(
                        c["center"],
                        (c["radius"] * math.cos(theta), c["radius"] * math.sin(theta)),
                    )
                )
        elif d <= tol or d > r + s + tol or d < abs(r - s) - tol:
            return []
        else:
            x = (r * r - s * s + d * d) / (2 * d)
            height_squared = r * r - x * x
            if height_squared < -tol * max(r, s):
                return []
            axis = _mul(delta, 1 / d)
            mid = _add(a["center"], _mul(axis, x))
            h = math.sqrt(max(0, height_squared))
            candidates = [
                _add(mid, (-axis[1] * h, axis[0] * h)),
                _add(mid, (axis[1] * h, -axis[0] * h)),
            ]
    else:
        circle, line = (a, b) if ac else (b, a)
        u = _sub(line["b"], line["a"])
        v = _sub(line["a"], circle["center"])
        q = _dot(u, u)
        t = -_dot(u, v) / q
        foot = _add(line["a"], _mul(u, t))
        height_squared = circle["radius"] ** 2 - _distance(foot, circle["center"]) ** 2
        if height_squared < -tol * circle["radius"]:
            return []
        dt = math.sqrt(max(0, height_squared) / q)
        candidates = [
            _add(line["a"], _mul(u, t - dt)),
            _add(line["a"], _mul(u, t + dt)),
        ]
    return [p for p in candidates if _contains(a, p, tol) and _contains(b, p, tol)]


def check(segments, radius, closed):
    sides = []
    for sign in (-1, 1):
        curves = []
        for s in segments:
            if s["kind"] == "line":
                tangent = _xz(s["tangent"])
                offset = (sign * radius * tangent[1], -sign * radius * tangent[0])
                curves.append(
                    {
                        "a": _add(_xz(s["start"]), offset),
                        "b": _add(_xz(s["end"]), offset),
                    }
                )
            else:
                r = s["radius"] - sign * radius * (1 if s["angle"] > 0 else -1)
                center = _xz(s["center"])
                a = _add(center, _mul(_sub(_xz(s["start"]), center), r / s["radius"]))
                b = _add(center, _mul(_sub(_xz(s["end"]), center), r / s["radius"]))
                curves.append(
                    {
                        "a": a,
                        "b": b,
                        "center": center,
                        "radius": r,
                        "turn": -math.radians(s["angle"]),
                    }
                )
        sides.append(curves)
    if closed:
        loops = sides
    else:
        reverse = [
            {
                **c,
                "a": c["b"],
                "b": c["a"],
                **({"turn": -c["turn"]} if "turn" in c else {}),
            }
            for c in reversed(sides[1])
        ]
        loops = [
            sides[0]
            + [{"a": sides[0][-1]["b"], "b": reverse[0]["a"]}]
            + reverse
            + [{"a": reverse[-1]["b"], "b": sides[0][0]["a"]}]
        ]
    curves = [(li, i, c) for li, loop in enumerate(loops) for i, c in enumerate(loop)]
    scale = max(
        radius, max(math.hypot(*p) for _, _, c in curves for p in (c["a"], c["b"]))
    )
    tol = 1e-9 * max(1, scale)
    for j, (li, i, a) in enumerate(curves):
        for other, (lj, k, b) in enumerate(curves[j + 1 :], j + 1):
            allowed = []
            if li == lj:
                size = len(loops[li])
                if (i + 1) % size == k:
                    allowed.append(a["b"])
                if (k + 1) % size == i:
                    allowed.append(b["b"])
            for point in _intersections(a, b, tol):
                if not any(_distance(point, p) <= tol for p in allowed):
                    raise LibraryError(
                        "rod.params.path",
                        "non-self-intersecting offset ribbon",
                        {"boundary_segments": [j, other], "intersection_xz": point},
                        ["nonintersecting tangent-connected path"],
                    )
