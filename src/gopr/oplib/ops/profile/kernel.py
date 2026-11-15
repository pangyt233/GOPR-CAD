"""Straight/circular planar boundaries only; deterministic native provenance."""

import math
from gopr.oplib.errors import LibraryError
from .._common import parameters
from gopr.oplib.ops._common import cad_boundary, profile_prism
from gopr.vec import Plane, Axis, CylFace


def _require(ok, path, expected, actual):
    if not ok:
        raise LibraryError("profile.params." + path, expected, actual)


def _outline(raw):
    points = []
    radii = []
    for vertex in raw["vertices"]:
        points.append(tuple(vertex["point"] if isinstance(vertex, dict) else vertex))
        radii.append(vertex.get("radius", 0) if isinstance(vertex, dict) else 0)
    n = len(points)

    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on(a, b, p):
        return abs(cross(a, b, p)) < 1e-10 and all(
            min(a[k], b[k]) - 1e-10 <= p[k] <= max(a[k], b[k]) + 1e-10 for k in (0, 1)
        )

    def intersect(a, b, c, d):
        cs = (cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b))
        return (
            cs[0] * cs[1] < 0
            and cs[2] * cs[3] < 0
            or on(a, b, c)
            or on(a, b, d)
            or on(c, d, a)
            or on(c, d, b)
        )

    for i in range(n):
        _require(
            math.dist(points[i], points[(i + 1) % n]) > 1e-10,
            f"shape.outline.vertices[{i}]",
            "distinct neighboring vertices",
            points[i],
        )
        for j in range(i + 1, n):
            if (i - j) % n in (1, n - 1):
                continue
            _require(
                not intersect(
                    points[i], points[(i + 1) % n], points[j], points[(j + 1) % n]
                ),
                "shape.outline.vertices",
                "simple non-self-intersecting polygon",
                [i, j],
            )
    area = (
        sum(a[0] * b[1] - a[1] * b[0] for a, b in zip(points, points[1:] + points[:1]))
        / 2
    )
    _require(abs(area) > 1e-10, "shape.outline.vertices", "positive-area outline", area)
    if area < 0:
        points.reverse()
        radii.reverse()
    corners = []
    for i, p in enumerate(points):
        previous, following = points[i - 1], points[(i + 1) % n]
        b = tuple(previous[k] - p[k] for k in (0, 1))
        f = tuple(following[k] - p[k] for k in (0, 1))
        lb, lf = math.hypot(*b), math.hypot(*f)
        b = tuple(v / lb for v in b)
        f = tuple(v / lf for v in f)
        theta = math.acos(max(-1, min(1, sum(b[k] * f[k] for k in (0, 1)))))
        r = radii[i]
        _require(
            not r or 1e-10 < theta < math.pi - 1e-10,
            f"shape.outline.vertices[{i}].radius",
            "fillet at a non-collinear corner",
            r,
        )
        offset = r / math.tan(theta / 2) if r else 0
        start = tuple(p[k] + offset * b[k] for k in (0, 1))
        end = tuple(p[k] + offset * f[k] for k in (0, 1))
        center = (
            tuple(p[k] + r * (b[k] + f[k]) / math.sin(theta) for k in (0, 1))
            if r
            else p
        )
        convex = cross(previous, p, following) > 0
        corners.append(
            dict(start=start, end=end, center=center, r=r, offset=offset, convex=convex)
        )
    segments = []
    line = arc = 0
    for i in range(n):
        j = (i + 1) % n
        a, b = corners[i], corners[j]
        length = math.dist(points[i], points[j])
        left = length - a["offset"] - b["offset"]
        _require(
            left >= -1e-9,
            f"shape.outline.vertices[{i}].radius",
            "neighboring fillets fit the shared straight edge",
            left,
        )
        if left > 1e-9:
            segments.append(
                dict(name=f"side{line}", kind="line", start=a["end"], end=b["start"])
            )
            line += 1
        if b["r"]:
            u = tuple(b["start"][k] + b["end"][k] - 2 * b["center"][k] for k in (0, 1))
            size = math.hypot(*u)
            mid = tuple(b["center"][k] + b["r"] * u[k] / size for k in (0, 1))
            segments.append(
                dict(
                    name=f"arc{arc}",
                    kind="arc",
                    start=b["start"],
                    end=b["end"],
                    mid=mid,
                    center=b["center"],
                    r=b["r"],
                    convex=b["convex"],
                )
            )
            arc += 1
    return segments


def _link(raw):
    bosses = raw["bosses"]
    angles = [0.0, 2 * math.pi]
    for i, a in enumerate(bosses):
        for j, b in enumerate(bosses[:i]):
            dx = a["center"][0] - b["center"][0]
            dy = a["center"][1] - b["center"][1]
            distance = math.hypot(dx, dy)
            _require(
                distance > abs(a["d"] - b["d"]) / 2,
                f"shape.link.bosses[{i}]",
                "distinct centers and no disk contained in another",
                [i, j],
            )
            phi = math.atan2(dy, dx)
            delta = math.acos((b["d"] - a["d"]) / (2 * distance))
            angles.extend(
                [(phi + delta) % (2 * math.pi), (phi - delta) % (2 * math.pi)]
            )
    angles = sorted(set(angles))
    intervals = []
    for a, b in zip(angles, angles[1:]):
        t = (a + b) / 2
        owner = max(
            range(len(bosses)),
            key=lambda i: (
                sum(
                    bosses[i]["center"][k] * v
                    for k, v in enumerate((math.cos(t), math.sin(t)))
                )
                + bosses[i]["d"] / 2
            ),
        )
        if intervals and intervals[-1][2] == owner:
            intervals[-1] = (intervals[-1][0], b, owner)
        else:
            intervals.append((a, b, owner))
    segments = []
    line = arc = 0

    def point(i, t):
        return tuple(
            bosses[i]["center"][k] + bosses[i]["d"] / 2 * v
            for k, v in enumerate((math.cos(t), math.sin(t)))
        )

    for index, (a, b, i) in enumerate(intervals):
        # Split a full circle if necessary; contained/coincident disks were rejected.
        segments.append(
            dict(
                name=f"arc{arc}",
                kind="arc",
                start=point(i, a),
                end=point(i, b),
                mid=point(i, (a + b) / 2),
                center=tuple(bosses[i]["center"]),
                r=bosses[i]["d"] / 2,
                convex=True,
            )
        )
        arc += 1
        following = intervals[(index + 1) % len(intervals)][2]
        end = point(i, b)
        start = point(following, b)
        if math.dist(end, start) > 1e-9:
            segments.append(dict(name=f"side{line}", kind="line", start=end, end=start))
            line += 1
    return segments


def validate(raw):
    p = parameters("profile", raw)
    variant, shape = next(iter(p["shape"].items()))
    if variant == "outline":
        _outline(shape)
    elif variant == "link":
        _link(shape)
    else:
        from . import section_kernel

        normalized = section_kernel.validate(
            {"length": p["thickness"], "section": shape}
        )
        p["shape"]["section"] = normalized["section"]
    return p


def _segments(p):
    variant, shape = next(iter(p["shape"].items()))
    return _outline(shape) if variant == "outline" else _link(shape)


def ports(raw):
    p = validate(raw)
    h = p["thickness"]
    variant, shape = next(iter(p["shape"].items()))
    if variant == "section":
        from . import section_kernel

        return {
            name.replace("round", "arc"): port
            for name, port in section_kernel.ports(
                {"length": h, "section": shape}
            ).items()
            if name != "axis"
        }
    out = {
        "bottom": Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "top": Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
    }
    for s in _segments(p):
        if s["kind"] == "line":
            a, b = s["start"], s["end"]
            length = math.dist(a, b)
            u = ((b[0] - a[0]) / length, (b[1] - a[1]) / length, 0)
            out[s["name"]] = Plane(
                ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, h / 2),
                (u[1], -u[0], 0),
                u,
                (0, 0, 1),
            )
        else:
            out[s["name"]] = CylFace(
                (*s["center"], 0), (0, 0, 1), s["r"], 0, h, s["convex"]
            )
    if variant == "link":
        out.update(
            {
                f"boss{i}": Axis((*b["center"], 0), (0, 0, 1))
                for i, b in enumerate(shape["bosses"])
            }
        )
    return out


def bbox(raw):
    p = validate(raw)
    variant, shape = next(iter(p["shape"].items()))
    h = p["thickness"]
    if variant == "section":
        from . import section_kernel

        return section_kernel.bbox({"length": h, "section": shape})
    points = []
    for s in _segments(p):
        points.extend([s["start"], s["end"]])
        if s["kind"] == "arc":
            c = s["center"]
            a = math.atan2(s["start"][1] - c[1], s["start"][0] - c[0])
            b = math.atan2(s["end"][1] - c[1], s["end"][0] - c[0])
            if s["convex"]:
                while b <= a:
                    b += 2 * math.pi
            else:
                while b >= a:
                    b -= 2 * math.pi
            lo, hi = sorted([a, b])
            points.extend(
                (
                    c[0] + s["r"] * math.cos(k * math.pi / 2),
                    c[1] + s["r"] * math.sin(k * math.pi / 2),
                )
                for k in range(
                    math.ceil(lo / (math.pi / 2)), math.floor(hi / (math.pi / 2)) + 1
                )
            )
    return (min(x for x, y in points), min(y for x, y in points), 0), (
        max(x for x, y in points),
        max(y for x, y in points),
        h,
    )


@cad_boundary("profile")
def make_with_ports(raw):
    p = validate(raw)
    variant, shape = next(iter(p["shape"].items()))
    h = p["thickness"]
    if variant == "section":
        from . import section_kernel

        solid, mapping = section_kernel.make_with_ports({"length": h, "section": shape})
        return solid, {
            name.replace("round", "arc"): faces for name, faces in mapping.items()
        }
    import cadquery as cq

    def v(p):
        return cq.Vector(*p, 0)

    edges = {
        s["name"]: (
            cq.Edge.makeLine(v(s["start"]), v(s["end"]))
            if s["kind"] == "line"
            else cq.Edge.makeThreePointArc(v(s["start"]), v(s["mid"]), v(s["end"]))
        )
        for s in _segments(p)
    }
    solid, mapping = profile_prism(edges, h)
    if not solid.isValid() or len(solid.Solids()) != 1:
        raise LibraryError(
            "profile.shape", "one valid planar profile extrusion", variant
        )
    return solid, mapping


def make(raw):
    return make_with_ports(raw)[0]
