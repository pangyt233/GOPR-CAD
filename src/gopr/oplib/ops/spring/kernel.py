"""Explicit round-wire compression spring, with no material/standard lookup.

End support planes are datum ports for all variants; ground faces retain exact
native provenance. In particular an unground wire end is never presented as a
flat physical face. User-approved simplified closed ends are circular inactive
end rings fused to a true helix, rather than a manufacturing end transition.
"""

import math
from gopr.vec import Plane, Axis
from gopr.oplib.errors import LibraryError
from .._common import parameters
from gopr.oplib.ops._common import cad_boundary, InternalFace, inherited_ports


def validate(raw):
    p = parameters("spring", raw)
    d = p["wire_d"]
    mean = _mean(p)
    if mean <= d:
        raise LibraryError(
            "spring.params.diameter", "mean diameter > wire diameter", mean
        )
    n = p["active_coils"]
    L = p["free_length"]
    R = mean / 2
    if p["ends"] == "open":
        # Circle sections are normal to the helix, not vertical disks. Solve
        # the requested free length from their actual axial projection.
        lo, hi = max(0, L - d), L
        for _ in range(80):
            H = (lo + hi) / 2
            pitch = H / n
            reach = d * R / math.hypot(R, pitch / (2 * math.pi))
            if H + reach < L:
                lo = H
            else:
                hi = H
        H = (lo + hi) / 2
        pitch = H / n
        turns = n
        start = (L - H) / 2
        transition = 0
    else:
        H = L if p["ends"] == "closed_ground" else L - d
        pitch = H / n
        turns = n + 2
    if pitch <= d:
        raise LibraryError(
            "spring.params.free_length", "effective-coil pitch > wire diameter", L
        )
    p.update(total_coils=turns, pitch=pitch)
    return p


def _mean(p):
    name, value = next(iter(p["diameter"].items()))
    return value if name == "mean_d" else value - p["wire_d"]


def _geometry(p):
    d = p["wire_d"]
    R = _mean(p) / 2
    n = p["active_coils"]
    L = p["free_length"]
    if p["ends"] == "open":
        return R, (L - p["pitch"] * n) / 2, 0
    return R, 0 if p["ends"] == "closed_ground" else d / 2, 0


def _height(p, u):
    _, start, _ = _geometry(p)
    return start + p["pitch"] * u, p["pitch"]


def _point(p, u):
    R, _, _ = _geometry(p)
    z, pitch = _height(p, u)
    a = 2 * math.pi * u
    return (R * math.cos(a), R * math.sin(a), z), (
        -2 * math.pi * R * math.sin(a),
        2 * math.pi * R * math.cos(a),
        pitch,
    )


def ports(raw):
    p = validate(raw)
    h = p["free_length"]
    return {
        "axis": Axis((0, 0, 0), (0, 0, 1)),
        "bottom": Plane((0, 0, 0), (0, 0, -1), (1, 0, 0), (0, -1, 0)),
        "top": Plane((0, 0, h), (0, 0, 1), (1, 0, 0), (0, 1, 0)),
    }


def bbox(raw):
    p = validate(raw)
    outer = (_mean(p) + p["wire_d"]) / 2
    return (-outer, -outer, 0), (outer, outer, p["free_length"])


@cad_boundary("spring")
def make_with_ports(raw):
    p = validate(raw)
    import cadquery as cq
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Fuse

    radius, start, _ = _geometry(p)
    height = p["pitch"] * p["active_coils"]
    path = cq.Wire.makeHelix(p["pitch"], height, radius).translate((0, 0, start))
    center, direction = _point(p, 0)
    section = cq.Wire.makeCircle(
        p["wire_d"] / 2, cq.Vector(*center), cq.Vector(*direction)
    )
    shape = cq.Solid.sweep(section, [], path, makeSolid=True, isFrenet=True)
    if not shape.isValid() or len(shape.Solids()) != 1:
        raise LibraryError("spring.params", "valid explicit active helix", p["ends"])
    mapping = {
        InternalFace(f"active_wire_{i}"): (face,)
        for i, face in enumerate(shape.Faces())
    }
    if p["ends"] != "open":
        # The end rings overlap the helix at its explicit endpoints; no exact
        # near-tangent end-to-next-turn contact is handed to the Boolean.
        for ordinal, z in enumerate((start, start + height)):
            piece = cq.Solid.makeTorus(
                radius, p["wire_d"] / 2, cq.Vector(0, 0, z), cq.Vector(0, 0, 1)
            )
            addition = {
                InternalFace(f"inactive_end_{ordinal}_{i}"): (face,)
                for i, face in enumerate(piece.Faces())
            }
            fuse = BRepAlgoAPI_Fuse(shape.wrapped, piece.wrapped)
            fuse.SetFuzzyValue(1e-6)
            fuse.Build()
            if not fuse.IsDone():
                raise LibraryError(
                    "spring.ends", "completed end-contact union", p["ends"]
                )
            shape = cq.Shape.cast(fuse.Shape())
            mapping = inherited_ports(shape, fuse, mapping, addition)
    if p["ends"] == "closed_ground":
        outer = _mean(p) + p["wire_d"]
        L = p["free_length"]
        slab = cq.Solid.makeBox(outer * 2, outer * 2, L, cq.Vector(-outer, -outer, 0))
        slab_map = {
            InternalFace(f"grinding_plane_{i}"): (f,)
            for i, f in enumerate(slab.Faces())
        }
        grind = BRepAlgoAPI_Common(shape.wrapped, slab.wrapped)
        grind.Build()
        if not grind.IsDone():
            raise LibraryError(
                "spring.ends", "completed two-plane end grinding", p["ends"]
            )
        shape = cq.Shape.cast(grind.Shape())
        mapping = inherited_ports(shape, grind, mapping, slab_map)
    if not shape.isValid() or len(shape.Solids()) != 1:
        raise LibraryError(
            "spring.ends",
            "one valid compression spring solid",
            {"valid": shape.isValid(), "solids": len(shape.Solids())},
        )
    # Closed periodic faces can be valid in memory yet acquire an unoriented
    # seam after STEP transfer. Split that parameterization once without
    # changing geometry, and carry exact native substitution history.
    from OCP.ShapeUpgrade import ShapeUpgrade_ShapeDivideAngle

    divide = ShapeUpgrade_ShapeDivideAngle(math.pi, shape.wrapped)
    divide.SetPrecision(1e-7)
    divide.SetMaxTolerance(1e-5)
    if p["ends"] == "closed_ground" and divide.Perform():
        result = cq.Shape.cast(divide.Result())
        context = divide.GetContext()
        actual = result.Faces()
        updated = {}
        for origin, faces in mapping.items():
            descendants = []
            for face in faces:
                replacement = cq.Shape.cast(context.Apply(face.wrapped))
                descendants.extend(replacement.Faces())
            selected = [
                face for face in actual if any(face.isSame(old) for old in descendants)
            ]
            if selected:
                updated[origin] = tuple(selected)
        if not result.isValid() or len(result.Solids()) != 1:
            raise LibraryError(
                "spring.sources",
                "valid single solid after native periodic-face splitting",
                None,
            )
        shape, mapping = result, updated
    return shape, mapping


def make(raw):
    return make_with_ports(raw)[0]
