"""Approved entrance-only completion for a radial cutter on cylinder/cone.

Nominal tool/frame/end dimensions remain fixed. Exact profile and surface
Boolean checks prove coverage; finite ray samples are not an admission proof.
"""

from dataclasses import dataclass
from ...errors import LibraryError
from ...types import ConeFace
from ....vec import CylFace, dot, sub, mul, add, norm, unit
from .._geometry import native_boundary, transform


@dataclass(frozen=True)
class CompletedEntry:
    tool: object
    extension: float
    prefix: object
    extrusion: object
    fusion: object
    entry_faces: tuple


def _union(shapes):
    result = shapes[0]
    for shape in shapes[1:]:
        result = result.fuse(shape)
    return result


@native_boundary("on_surface.entry")
def complete(tool, frame, host, part):
    import cadquery as cq
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCP.gp import gp_Vec

    face = host.geometry
    if (
        host.role != "surface"
        or not isinstance(face, (CylFace, ConeFace))
        or not host.faces
    ):
        raise LibraryError(
            "on_surface.entry.host",
            "current cylindrical/conical surface port",
            host.role,
        )
    axis = face.dir
    station = dot(sub(frame.origin, face.origin), axis)
    center = add(face.origin, mul(axis, station))
    radial = sub(frame.origin, center)
    if norm(radial) < 1e-9 or abs(dot(frame.z, axis)) > 1e-6:
        raise LibraryError(
            "on_surface.entry.frame", "radial feature frame", frame.origin
        )
    radius = face.radius if isinstance(face, CylFace) else face.radius_at(station)
    expected = mul(unit(radial), -1 if face.convex else 1)
    if abs(norm(radial) - radius) > 0.001 or norm(sub(frame.z, expected)) > 1e-6:
        raise LibraryError(
            "on_surface.entry.frame",
            "nominal host radius and inward material direction",
            frame.z,
        )
    inverse = transform(frame).Inverted()

    def local(shape):
        return cq.Shape.cast(
            BRepBuilderAPI_Transform(shape.wrapped, inverse, True).Shape()
        )

    # Analytic host volume establishes the unique near radial branch, while
    # actual face history below establishes that the selected patch survives.
    base = add(face.origin, mul(axis, face.t0))
    height = face.t1 - face.t0
    solid = (
        cq.Solid.makeCylinder(face.radius, height, cq.Vector(*base), cq.Vector(*axis))
        if isinstance(face, CylFace)
        else cq.Solid.makeCone(
            face.r0, face.r1, height, cq.Vector(*base), cq.Vector(*axis)
        )
    )
    analytic = local(solid)
    side = next(f for f in analytic.Faces() if f.geomType() in ("CYLINDER", "CONE"))
    actual = cq.Compound.makeCompound([local(f) for f in host.faces])
    current = local(part)
    caps = [
        f
        for f in tool.Faces()
        if f.geomType() == "PLANE"
        and abs(f.BoundingBox().zmin) < 1e-7
        and abs(f.BoundingBox().zmax) < 1e-7
    ]
    if not caps:
        raise LibraryError(
            "on_surface.entry.profile", "planar entry section at local z=0", None
        )
    profile = _union(caps)
    area = profile.Area()
    area_tol = 1e-8 * max(area, 1)

    # The radial silhouette is an exact rectangle/trapezoid in the entry
    # plane. Subtracting it checks the entire profile, including inner wires.
    def point(p):
        q = sub(p, frame.origin)
        return (dot(q, frame.x), dot(q, frame.y), dot(q, frame.z))

    start = point(base)
    end = point(add(base, mul(axis, height)))
    a = (dot(axis, frame.x), dot(axis, frame.y))
    b = (-a[1], a[0])
    r0, r1 = (
        (face.radius, face.radius) if isinstance(face, CylFace) else (face.r0, face.r1)
    )
    points = [
        (start[0] - b[0] * r0, start[1] - b[1] * r0, 0),
        (end[0] - b[0] * r1, end[1] - b[1] * r1, 0),
        (end[0] + b[0] * r1, end[1] + b[1] * r1, 0),
        (start[0] + b[0] * r0, start[1] + b[1] * r0, 0),
    ]
    silhouette = cq.Face.makeFromWires(
        cq.Wire.makePolygon([cq.Vector(*p) for p in points], close=True)
    )
    if profile.cut(silhouette).Area() > area_tol:
        raise LibraryError(
            "on_surface.entry.profile",
            "complete entry section within the selected host silhouette",
            "profile extends beyond host radius or axial ends",
        )

    def prism(lo, hi):
        return _union(
            [
                cq.Solid.extrudeLinear(
                    f.outerWire(), f.innerWires(), cq.Vector(0, 0, hi - lo)
                ).translate((0, 0, lo))
                for f in caps
            ]
        )

    box = side.BoundingBox()
    axis_z = radius if face.convex else -radius
    lower, upper = (
        (box.zmin - 1e-6, axis_z) if face.convex else (axis_z, box.zmax + 1e-6)
    )
    patch = side.intersect(prism(lower, upper))
    patch_area = patch.Area()
    patch_tol = 1e-8 * max(patch_area, 1)
    if patch_area <= 1e-9 or patch.cut(actual).Area() > patch_tol:
        raise LibraryError(
            "on_surface.entry.host",
            "entire first-hit patch present on the selected current face",
            "missing or ambiguous current surface coverage",
        )
    extension = max(0, -patch.BoundingBox().zmin) + 1e-6
    extrusion = BRepPrimAPI_MakePrism(
        profile.wrapped, gp_Vec(0, 0, -extension), True, True
    )
    prefix = cq.Shape.cast(extrusion.Shape())
    fusion = BRepAlgoAPI_Fuse(tool.wrapped, prefix.wrapped)
    fusion.Build()
    completed = cq.Shape.cast(fusion.Shape())
    if not completed.isValid() or len(completed.Solids()) != len(tool.Solids()):
        raise LibraryError(
            "on_surface.entry.tool",
            "valid entrance extension preserving tool solid count",
            None,
        )
    if patch.cut(completed).Area() > patch_tol:
        raise LibraryError(
            "on_surface.entry.profile",
            "tool reaches the complete selected entry patch before its fixed end",
            "depth/profile does not reach the whole host section",
        )
    # At the approach section there must already be exterior/void, and no
    # foreign material may precede the selected host surface along the prefix.
    start_profile = profile.translate((0, 0, -extension))
    if start_profile.intersect(current).Area() > area_tol:
        raise LibraryError(
            "on_surface.entry.approach",
            "complete approach section in exterior or an existing cavity",
            None,
        )
    # Some entry points lie at positive z (e.g. the flanks of a cylindrical
    # host). Check the complete approach corridor, not only the added prefix.
    approach = prism(-extension, max(0, patch.BoundingBox().zmax) + 1e-6)
    actual_added = approach.intersect(current)
    expected_added = (
        approach.intersect(analytic) if face.convex else approach.cut(analytic)
    )
    volume_tol = 1e-8 * max(approach.Volume(), 1)
    unexpected = actual_added.Volume()
    # Empty material sets are ordinary for an external cylindrical entry.
    # OCC cannot subtract two empty compounds; their set difference is empty.
    if unexpected > volume_tol and expected_added.Volume() > volume_tol:
        unexpected = actual_added.cut(expected_added).Volume()
    if unexpected > volume_tol:
        raise LibraryError(
            "on_surface.entry.approach",
            "no material before the selected host entry",
            "obstruction in the entrance extension",
        )
    # Prefix lives strictly at z<=0: no shift, scale or added depth at the end.
    return CompletedEntry(completed, extension, prefix, extrusion, fusion, tuple(caps))


@native_boundary("on_surface.entry.sources")
def complete_tracked(tracked, frame, host, part, origin):
    """Carry the actual entrance extrusion and fuse history into the cutter.

    Added side faces are internal entrance-extension faces, not relabelled as
    a public cone/cylinder wall. Their original cap/edge ancestry is retained.
    """
    import cadquery as cq
    from OCP.TopAbs import TopAbs_FACE
    from ...build import FaceRecord, seed, propagate

    completed = complete(tracked.shape, frame, host, part)
    records = []
    for cap in completed.entry_faces:
        sources = [r for r in tracked.faces if r.face.isSame(cap)]
        if not sources:
            raise LibraryError(
                "on_surface.entry.sources", "attributed original entry cap", None
            )
        prior = frozenset(o for r in sources for o in r.sources | r.ancestors)
        for method in ("FirstShape", "LastShape"):
            end = getattr(completed.extrusion, method)(cap.wrapped)
            for face in cq.Shape.cast(end).Faces():
                records.append(FaceRecord(face, frozenset([origin]), prior))
        for edge in cap.Edges():
            adjacent = [
                r for r in tracked.faces if any(e.isSame(edge) for e in r.face.Edges())
            ]
            prior = frozenset(o for r in adjacent for o in r.sources | r.ancestors)
            for face in completed.extrusion.Generated(edge.wrapped):
                if face.ShapeType() == TopAbs_FACE:
                    records.append(
                        FaceRecord(cq.Face(face), frozenset([origin]), prior)
                    )
    prefix = seed(completed.prefix, records)
    return propagate(completed.tool, completed.fusion, (tracked, prefix))
