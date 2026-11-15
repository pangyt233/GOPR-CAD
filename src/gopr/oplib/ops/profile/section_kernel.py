"""Construct constant-section profile solids and their boundary ports."""

from functools import lru_cache
from pathlib import Path
from gopr.oplib.spec import OpSpec, load_data, validate_parameters
from gopr.oplib.errors import LibraryError
from gopr.oplib.ops._common import cad_boundary


@lru_cache(None)
def definition():
    path = Path(__file__).parent / "section_body_spec.yaml"
    return OpSpec.parse(load_data(path), str(path))


def validate(raw):
    p = validate_parameters(raw, definition().params, "section_body.params")
    shape, s = next(iter(p["section"].items()))
    w, h = s["width"], s["height"]

    def require(ok, path, meaning, actual):
        if not ok:
            raise LibraryError("section_body.params." + path, meaning, actual)

    if shape == "box":
        t = s["wall"]
        require(
            2 * t < min(w, h), "section.box.wall", "twice wall < min(width,height)", t
        )
        r = s["outside_r"]
        require(
            r < min(w, h) / 2,
            "section.box.outside_r",
            "outside radius < half the smaller section dimension",
            r,
        )
        require(
            r == 0 or r >= t,
            "section.box.outside_r",
            "sharp corners or outside radius >= wall for the concentric wall profile",
            r,
        )
    elif shape == "angle":
        t = s["wall"]
        require(t < min(w, h), "section.angle.wall", "wall < min(width,height)", t)
        require(
            s["inside_r"] + s["toe_r"] < min(w - t, h - t),
            "section.angle.inside_r",
            "root and toe radii fit the remaining straight legs",
            [s["inside_r"], s["toe_r"]],
        )
        require(
            s["toe_r"] <= t, "section.angle.toe_r", "toe radius <= wall", s["toe_r"]
        )
    else:
        web, flange = s["web"], s["flange"]
        if shape == "channel":
            require(
                2 * flange < w and web < h,
                "section.channel",
                "two flanges fit width and web fits height",
                [web, flange],
            )
            require(
                2 * s["inside_r"] < w - 2 * flange
                and s["inside_r"] + s["toe_r"] < h - web,
                "section.channel.inside_r",
                "corner radii leave the channel opening and straight walls",
                s["inside_r"],
            )
            require(
                s["toe_r"] <= flange,
                "section.channel.toe_r",
                "toe radius <= flange",
                s["toe_r"],
            )
        else:
            layers = 2 if shape == "i" else 1
            require(
                web < w and layers * flange < h,
                "section." + shape,
                "web < width and flanges leave positive web height",
                [web, flange],
            )
            clear_height = (h - layers * flange) / (2 if shape == "i" else 1)
            require(
                s["inside_r"] < min((w - web) / 2, clear_height),
                "section." + shape + ".inside_r",
                "root radius fits web-flange bays",
                s["inside_r"],
            )
    return p


def bbox(raw):
    p = validate(raw)
    _, s = next(iter(p["section"].items()))
    return (-s["width"] / 2, -s["height"] / 2, 0), (
        s["width"] / 2,
        s["height"] / 2,
        p["length"],
    )


def _loops(p):
    shape, s = next(iter(p["section"].items()))
    w, h = s["width"], s["height"]
    x, y = w / 2, h / 2
    if shape == "box":
        t = s["wall"]
        r = s["outside_r"]
        return [
            ([(-x, -y), (x, -y), (x, y), (-x, y)], [r] * 4),
            (
                [(-x + t, -y + t), (-x + t, y - t), (x - t, y - t), (x - t, -y + t)],
                [max(0, r - t)] * 4,
            ),
        ]
    if shape == "angle":
        t = s["wall"]
        points = [
            (-x, -y),
            (x, -y),
            (x, -y + t),
            (-x + t, -y + t),
            (-x + t, y),
            (-x, y),
        ]
        radii = {2: s["toe_r"], 3: s["inside_r"], 4: s["toe_r"]}
    elif shape == "channel":
        a, b = s["web"], s["flange"]
        points = [
            (-x, -y),
            (x, -y),
            (x, y),
            (x - b, y),
            (x - b, -y + a),
            (-x + b, -y + a),
            (-x + b, y),
            (-x, y),
        ]
        radii = {3: s["toe_r"], 4: s["inside_r"], 5: s["inside_r"], 6: s["toe_r"]}
    else:
        a, b = s["web"] / 2, s["flange"]
        if shape == "tee":
            points = [
                (-x, -y),
                (x, -y),
                (x, -y + b),
                (a, -y + b),
                (a, y),
                (-a, y),
                (-a, -y + b),
                (-x, -y + b),
            ]
            radii = {3: s["inside_r"], 6: s["inside_r"]}
        else:
            points = [
                (-x, -y),
                (x, -y),
                (x, -y + b),
                (a, -y + b),
                (a, y - b),
                (x, y - b),
                (x, y),
                (-x, y),
                (-x, y - b),
                (-a, y - b),
                (-a, -y + b),
                (-x, -y + b),
            ]
            radii = {
                3: s["inside_r"],
                4: s["inside_r"],
                9: s["inside_r"],
                10: s["inside_r"],
            }
    return [(points, [radii.get(i, 0) for i in range(len(points))])]


def _segments(p):
    import math

    loops = []
    line_index = arc_index = 0
    for points, radii in _loops(p):
        corners = []
        n = len(points)
        for i, (x, y) in enumerate(points):
            previous, following = points[i - 1], points[(i + 1) % n]
            back = (previous[0] - x, previous[1] - y)
            forward = (following[0] - x, following[1] - y)
            lb, lf = math.hypot(*back), math.hypot(*forward)
            back = tuple(v / lb for v in back)
            forward = tuple(v / lf for v in forward)
            r = radii[i]
            start = (x + r * back[0], y + r * back[1])
            end = (x + r * forward[0], y + r * forward[1])
            center = (x + r * (back[0] + forward[0]), y + r * (back[1] + forward[1]))
            convex = (-back[0] * forward[1] + back[1] * forward[0]) > 0
            corners.append((start, end, center, r, convex))
        segments = []
        for i in range(n):
            following = (i + 1) % n
            start = corners[i][1]
            end = corners[following][0]
            a, b = points[i], points[following]
            edge = (b[0] - a[0], b[1] - a[1])
            length = math.hypot(*edge)
            remaining = length - radii[i] - radii[following]
            if remaining < -1e-8:
                raise LibraryError(
                    "section_body.corner",
                    "corner radii leave nonnegative straight edge",
                    remaining,
                )
            if remaining > 1e-8:
                tangent = (edge[0] / length, edge[1] / length)
                segments.append(
                    {
                        "name": f"side{line_index}",
                        "kind": "line",
                        "start": start,
                        "end": end,
                        "normal": (tangent[1], -tangent[0], 0),
                        "tangent": (*tangent, 0),
                    }
                )
                line_index += 1
            first, last, center, r, convex = corners[following]
            if r:
                mid = (
                    center[0]
                    + ((first[0] - center[0]) + (last[0] - center[0])) / math.sqrt(2),
                    center[1]
                    + ((first[1] - center[1]) + (last[1] - center[1])) / math.sqrt(2),
                )
                segments.append(
                    {
                        "name": f"round{arc_index}",
                        "kind": "arc",
                        "start": first,
                        "end": last,
                        "mid": mid,
                        "center": center,
                        "r": r,
                        "convex": convex,
                    }
                )
                arc_index += 1
        loops.append(segments)
    return loops


def ports(raw):
    from gopr.vec import Plane, Axis, CylFace

    p = validate(raw)
    length = p["length"]
    result = {
        "bottom": Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "top": Plane((0, 0, length), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
        "axis": Axis((0, 0, 0), (0, 0, 1)),
    }
    for loop in _segments(p):
        for edge in loop:
            if edge["kind"] == "line":
                a, b = edge["start"], edge["end"]
                result[edge["name"]] = Plane(
                    ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, length / 2),
                    edge["normal"],
                    edge["tangent"],
                    (0, 0, 1),
                )
            else:
                result[edge["name"]] = CylFace(
                    (*edge["center"], 0),
                    (0, 0, 1),
                    edge["r"],
                    0,
                    length,
                    edge["convex"],
                )
    return result


@cad_boundary("section_body")
def make_with_ports(raw):
    p = validate(raw)
    import cadquery as cq
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec
    from OCP.BRepCheck import BRepCheck_Analyzer

    loops = _segments(p)
    wires = []
    assembled = {}
    for loop in loops:
        wire = BRepBuilderAPI_MakeWire()
        for edge in loop:
            a, b = [cq.Vector(*point, 0) for point in (edge["start"], edge["end"])]
            curve = (
                cq.Edge.makeLine(a, b)
                if edge["kind"] == "line"
                else cq.Edge.makeThreePointArc(a, cq.Vector(*edge["mid"], 0), b)
            )
            wire.Add(curve.wrapped)
            assembled[edge["name"]] = wire.Edge()
        if not wire.IsDone():
            raise LibraryError(
                "section_body.profile", "closed connected wire", "native wire failure"
            )
        wires.append(wire.Wire())
    face = BRepBuilderAPI_MakeFace(wires[0], True)
    for wire in wires[1:]:
        face.Add(wire)
    if not face.IsDone() or not BRepCheck_Analyzer(face.Face()).IsValid():
        raise LibraryError(
            "section_body.profile", "valid section face", "native face failure"
        )
    maker = BRepPrimAPI_MakePrism(face.Face(), gp_Vec(0, 0, p["length"]), True, True)
    shape = cq.Shape.cast(maker.Shape())
    mapping = {
        "bottom": (cq.Face(maker.FirstShape()),),
        "top": (cq.Face(maker.LastShape()),),
    }
    mapping.update(
        {
            name: tuple(cq.Face(f) for f in maker.Generated(edge))
            for name, edge in assembled.items()
        }
    )
    return shape, mapping


def make(raw):
    return make_with_ports(raw)[0]
