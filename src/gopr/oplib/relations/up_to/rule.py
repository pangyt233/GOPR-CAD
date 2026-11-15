"""First-hit termination of an explicit profile by actual target faces.

All inputs/outputs use the feature's local coordinates (+Z into material).
Each target fragment sweeps its downstream region away. Selecting merely an
entry-connected split solid is insufficient when an earlier patch is partial.
This native rule does not select hosts or generate Graph parameter decisions.
"""

from dataclasses import dataclass, replace
from ...errors import LibraryError
from .._geometry import native_boundary


@dataclass(frozen=True)
class Termination:
    shape: object
    depth_bounds: tuple
    envelope_height: float
    prism_history: object
    # (input target index, clipping algorithm, sweep algorithm, cut algorithm, input fragment)
    # Retained native history permits later feature/port provenance integration.
    steps: tuple
    target_transforms: tuple = ()
    profile: object = None
    targets: tuple = ()


def _solid(shape, path):
    import cadquery as cq

    if not shape.isValid() or len(shape.Solids()) != 1:
        raise LibraryError(
            path,
            "one valid finite solid",
            {"valid": shape.isValid(), "solids": len(shape.Solids())},
        )
    volume = shape.Volume(1e-9)
    if volume < 0:
        shape = cq.Shape.cast(shape.wrapped.Reversed())
        volume = -volume
    if volume <= 0:
        raise LibraryError(path, "positive finite volume", volume)
    return shape


def _has_area(shape):
    # Topological zero-area edges/vertices do not represent an uncovered region.
    # No fraction-of-profile allowance can hide a substantial hole in a large face.
    return any(face.Area() > 1e-12 for face in shape.Faces())


@native_boundary("up_to")
def first_hit(profile, targets):
    """Extrude a z=0 profile to its first positive target hit on every ray.

    The temporary envelope is derived only from actual target bounds. Its
    height is not a requested or nominal depth. The returned boundary is the
    target surface itself, potentially nonplanar or discontinuous in depth.
    Missing coverage, zero-depth entry and invalid sweeps are explicit errors.
    """
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
    from OCP.TopAbs import TopAbs_FORWARD
    from OCP.gp import gp_Vec

    if (
        not isinstance(profile, cq.Face)
        or not profile.isValid()
        or profile.geomType() != "PLANE"
    ):
        raise LibraryError(
            "up_to.profile", "one valid planar entry face", type(profile).__name__
        )
    box = profile.BoundingBox()
    if abs(box.zmin) > 1e-7 or abs(box.zmax) > 1e-7 or profile.Area() <= 0:
        raise LibraryError(
            "up_to.profile",
            "positive entry area in the local z=0 plane",
            [box.zmin, box.zmax],
        )
    targets = tuple(targets)
    if not targets or any(
        not isinstance(f, cq.Face) or not f.isValid() for f in targets
    ):
        raise LibraryError(
            "up_to.face", "nonempty current target face set", len(targets)
        )
    farthest = max(face.BoundingBox().zmax for face in targets)
    if farthest <= 0:
        raise LibraryError(
            "up_to.face", "target reachable along positive local Z", farthest
        )
    height = farthest + max(1, abs(farthest) * 1e-6)
    prism = BRepPrimAPI_MakePrism(profile.wrapped, gp_Vec(0, 0, height), True, True)
    if not prism.IsDone():
        raise LibraryError("up_to.profile", "completed profile extrusion", None)
    envelope = _solid(cq.Shape.cast(prism.Shape()), "up_to.profile")
    end = profile.translate((0, 0, height))
    remaining = envelope
    steps = []
    for index, target in enumerate(targets):
        clip = BRepAlgoAPI_Common(target.wrapped, envelope.wrapped)
        clip.Build()
        if not clip.IsDone():
            raise LibraryError(
                "up_to.face", "completed target/profile intersection", index
            )
        for fragment in cq.Shape.cast(clip.Shape()).Faces():
            # The prism is finite and extends beyond the construction envelope,
            # so its intersection with that envelope is the complete ray shadow.
            # A hole wall carries reversed material-boundary orientation.
            # This temporary prism represents a ray shadow, not that material
            # boundary. Normalize its topological orientation before sweeping:
            # OCC can otherwise create invalid shells at a periodic seam.
            # Oriented() preserves the same surface, wires and native identity.
            sweep = BRepPrimAPI_MakePrism(
                fragment.wrapped.Oriented(TopAbs_FORWARD),
                gp_Vec(0, 0, height + 1),
                True,
                True,
            )
            if not sweep.IsDone():
                raise LibraryError("up_to.face", "completed target shadow", index)
            shadow = _solid(cq.Shape.cast(sweep.Shape()), "up_to.face.shadow")
            cut = BRepAlgoAPI_Cut(remaining.wrapped, shadow.wrapped)
            cut.Build()
            if not cut.IsDone():
                raise LibraryError(
                    "up_to.face", "completed first-hit subtraction", index
                )
            remaining = _solid(cq.Shape.cast(cut.Shape()), "up_to.result")
            steps.append((index, clip, sweep, cut, fragment))
    if not steps or _has_area(end.intersect(remaining)):
        raise LibraryError(
            "up_to.coverage",
            "every profile ray reaches the selected target",
            "uncovered entry section",
        )
    if _has_area(profile.cut(remaining)):
        raise LibraryError(
            "up_to.entry",
            "complete entry section retained before the target",
            "target at or behind part of entry",
        )
    terminal = [
        piece for face in targets for piece in face.intersect(remaining).Faces()
    ]
    if not terminal:
        raise LibraryError("up_to.face", "actual terminating target patches", None)
    bounds = (
        min(f.BoundingBox().zmin for f in terminal),
        max(f.BoundingBox().zmax for f in terminal),
    )
    return Termination(
        remaining, bounds, height, prism, tuple(steps), profile=profile, targets=targets
    )


@native_boundary("up_to.sources")
def traced(result, *, wall_origin, cap_origin, termination_origin, target_sources):
    """Trace a first-hit solid through its retained native construction history.

    The caller supplies origins; this geometric layer invents no public port.
    Target sources are per input face and become ancestry of new terminations,
    never aliases that resurrect the target as another feature's public face.
    """
    import cadquery as cq
    from OCP.TopAbs import TopAbs_FACE
    from ...build import FaceRecord, TrackedShape, seed, propagate

    if len(target_sources) != len(result.targets):
        raise LibraryError(
            "up_to.sources",
            "one source set per actual target face",
            len(target_sources),
        )

    def prism_records(maker, profile, side, cap, prior=frozenset()):
        records = []
        for method in ("FirstShape", "LastShape"):
            for face in cq.Shape.cast(getattr(maker, method)(profile.wrapped)).Faces():
                records.append(FaceRecord(face, frozenset([cap]), prior))
        for edge in profile.Edges():
            for face in maker.Generated(edge.wrapped):
                if face.ShapeType() == TopAbs_FACE:
                    records.append(FaceRecord(cq.Face(face), frozenset([side]), prior))
        return records

    prism = result.prism_history
    current = seed(
        cq.Shape.cast(prism.Shape()),
        prism_records(prism, result.profile, wall_origin, cap_origin),
    )
    for index, clip, sweep, cut, fragment in result.steps:
        target = result.targets[index]
        sources = frozenset(target_sources[index])
        if not sources:
            raise LibraryError(
                "up_to.sources", "explicit ancestry for target face", index
            )
        clipped = propagate(
            cq.Shape.cast(clip.Shape()),
            clip,
            (TrackedShape(target, (FaceRecord(target, sources),)),),
        )
        # MakePrism(copy=True) creates a different FirstShape. Retain its
        # actual input fragment instead of matching the copied output by shape.
        matching = [r for r in clipped.faces if r.face.isSame(fragment)]
        if not matching:
            raise LibraryError(
                "up_to.sources", "native clipped fragment identity", index
            )
        prior = frozenset(o for rec in matching for o in rec.sources | rec.ancestors)
        records = []
        for rec in matching:
            records.extend(
                prism_records(
                    sweep, rec.face, termination_origin, termination_origin, prior
                )
            )
        shadow = seed(cq.Shape.cast(sweep.Shape()), records)
        current = propagate(cq.Shape.cast(cut.Shape()), cut, (current, shadow))
    if any(
        any(face.isSame(r.face) for r in current.faces) is False
        for face in result.shape.Faces()
    ):
        raise LibraryError(
            "up_to.sources", "final history result matches termination shape", None
        )
    return current


@native_boundary("up_to.face")
def at_port(profile, frame, target):
    """Use an already bound current surface or analytic datum in a feature frame.

    The result is local to that feature, ready for subsequent native execution.
    A datum plane is unbounded; its temporary projected rectangle covers exactly
    the entry bounding rectangle without inventing an engineering dimension.
    """
    import cadquery as cq
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform
    from ....vec import Plane, dot, sub
    from .._geometry import transform

    if target.role == "datum" and isinstance(target.geometry, Plane):
        plane = target.geometry
        n = tuple(dot(plane.normal, a) for a in (frame.x, frame.y, frame.z))
        if abs(n[2]) < 1e-9:
            raise LibraryError(
                "up_to.face",
                "datum plane intersecting the feature rays transversely",
                n,
            )
        d = dot(plane.normal, sub(plane.origin, frame.origin))
        b = profile.BoundingBox()
        points = [
            cq.Vector(x, y, (d - n[0] * x - n[1] * y) / n[2])
            for x, y in (
                (b.xmin, b.ymin),
                (b.xmax, b.ymin),
                (b.xmax, b.ymax),
                (b.xmin, b.ymax),
            )
        ]
        face = cq.Face.makeFromWires(cq.Wire.makePolygon(points, close=True))
        return first_hit(profile, (face,))
    if target.role != "surface" or not target.faces:
        raise LibraryError(
            "up_to.face",
            "bound current surface faces or an analytic plane datum",
            target.role,
        )
    inverse = transform(frame).Inverted()
    faces = []
    history = []
    for face in target.faces:
        operation = BRepBuilderAPI_Transform(face.wrapped, inverse, True)
        if not operation.IsDone():
            raise LibraryError(
                "up_to.face", "completed inverse target transform", target.name
            )
        faces.append(cq.Shape.cast(operation.Shape()))
        history.append(operation)
    return replace(first_hit(profile, faces), target_transforms=tuple(history))
