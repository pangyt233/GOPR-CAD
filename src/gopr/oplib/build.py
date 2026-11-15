"""B-rep history core. CAD entry points must run in the server container.

No analytic matcher is used as a substitute for boolean/feature history.
Dispatch uses native constructor provenance where implemented; missing kernel
source mappings remain explicit implementation gaps.
"""

from dataclasses import dataclass
from .errors import LibraryError


@dataclass(frozen=True, order=True)
class Origin:
    feature: str
    instance: int
    port: str | None
    internal_role: str | None = None


@dataclass(frozen=True)
class FaceRecord:
    face: object
    sources: frozenset
    ancestors: frozenset = frozenset()


@dataclass(frozen=True)
class TrackedShape:
    shape: object
    faces: tuple


def _native(shape):
    return getattr(shape, "wrapped", shape)


def _same(a, b):
    return _native(a).IsSame(_native(b))


def _descendants(history, method, shape):
    callback = getattr(history, method, None)
    return list(callback(_native(shape))) if callback else []


def propagate(result, history, inputs, *, operation=None, edge_ancestry=()):
    """Carry exact topological ancestry through a completed OCC algorithm.

    `edge_ancestry` supplies (selected edge, adjacent face records) for modifiers.
    New modifier faces have the approved null-port origin, with ancestral faces
    retained separately. Unmapped output faces fail explicitly.
    """
    faces = list(result.Faces())
    sources = [set() for _ in faces]
    ancestors = [set() for _ in faces]

    def attach(target, origins, prior):
        for i, face in enumerate(faces):
            if _same(target, face):
                sources[i].update(origins)
                ancestors[i].update(prior)

    for tracked in inputs:
        for record in tracked.faces:
            attach(record.face, record.sources, record.ancestors)
            for target in _descendants(history, "Modified", record.face):
                attach(target, record.sources, record.ancestors)
            for target in _descendants(history, "Generated", record.face):
                attach(
                    target,
                    {operation} if operation else record.sources,
                    record.ancestors | record.sources
                    if operation
                    else record.ancestors,
                )
    for edge, adjacent in edge_ancestry:
        if operation is None:
            raise LibraryError(
                "build.operation", "modifier origin for generated edge faces", None
            )
        prior = frozenset(o for rec in adjacent for o in rec.sources | rec.ancestors)
        for target in _descendants(history, "Generated", edge):
            attach(target, {operation}, prior)
    records = []
    for i, face in enumerate(faces):
        if not sources[i]:
            raise LibraryError(
                f"build.faces[{i}].source", "topological history mapping", None
            )
        records.append(FaceRecord(face, frozenset(sources[i]), frozenset(ancestors[i])))
    return TrackedShape(result, tuple(records))


def seed(shape, records):
    """Require a supplied source for every kernel face; no guessed port names."""
    result = []
    actual = list(shape.Faces())
    for i, face in enumerate(actual):
        matches = [r for r in records if _same(r.face, face)]
        if not matches or any(not r.sources for r in matches):
            raise LibraryError(
                f"build.seed.faces[{i}]",
                "explicit feature/instance/port attribution",
                None,
            )
        result.append(
            FaceRecord(
                face,
                frozenset(s for r in matches for s in r.sources),
                frozenset(s for r in matches for s in r.ancestors),
            )
        )
    if any(not any(_same(r.face, f) for f in actual) for r in records):
        raise LibraryError(
            "build.seed.sources",
            "only faces belonging to the supplied shape",
            "foreign face",
        )
    return TrackedShape(shape, tuple(result))


def make_operator(library, op, params, feature, instance):
    """Capture face identities directly from this kernel's own construction.

    No post-Boolean geometric search, fixture labels or implicit null origins.
    Kernels explicitly identify approved internal faces separately from ports.
    Missing constructor provenance is an implementation gap, not an Op GAP.
    """
    from .relations.placement import kernel_for
    from .ops._common import InternalFace

    kernel = kernel_for(op, library)
    constructor = getattr(kernel, "make_with_ports", None)
    if constructor is None:
        raise LibraryError(
            "build." + feature + ".sources",
            "implemented native constructor face provenance",
            op,
            ["complete constructor provenance before executing this operation"],
        )
    shape, ports = constructor(params)
    records = []
    for name, faces in ports.items():
        if isinstance(name, InternalFace):
            origin = Origin(feature, instance, None, name.role)
        else:
            definition = library.ops[op].port(name, "build." + feature + ".sources")
            if definition["role"] != "surface":
                raise LibraryError(
                    "build." + feature + ".sources", "physical surface port", name
                )
            origin = Origin(feature, instance, name)
        for face in faces:
            records.append(FaceRecord(face, frozenset([origin])))
    return seed(shape, records)


def boolean(left, right, effect):
    """One fuse/cut step with preserved native boolean history, without clean()."""
    if effect not in ("add", "cut"):
        raise LibraryError("build.effect", "boolean effect", effect, ["add", "cut"])
    try:
        import cadquery as cq
        from OCP.BRepAlgoAPI import (
            BRepAlgoAPI_Fuse,
            BRepAlgoAPI_Cut,
            BRepAlgoAPI_Common,
        )
        from OCP.TopTools import TopTools_ListOfShape

        def operation(cls):
            # Below the 0.001 mm dimensional contract, but above native edge
            # tolerances: near-tangent fillet/groove intersections otherwise
            # may silently produce an empty Common (M6 C01-02/p05).
            arguments = TopTools_ListOfShape()
            arguments.Append(_native(left.shape))
            tools = TopTools_ListOfShape()
            tools.Append(_native(right.shape))
            algorithm = cls()
            algorithm.SetArguments(arguments)
            algorithm.SetTools(tools)
            algorithm.SetFuzzyValue(1e-6)
            algorithm.Build()
            return algorithm

        if effect == "cut":
            # A valid unchanged solid is not evidence that a cutter reached
            # material. Intersect actual solids, rather than testing its center
            # or subtracting nearly equal whole-part volumes.
            contact = operation(BRepAlgoAPI_Common)
            if not contact.IsDone():
                raise LibraryError(
                    "build.contact", "completed material intersection", None
                )
            overlap = cq.Shape.cast(contact.Shape())
            if not overlap.Solids() or overlap.Volume() <= 0:
                raise LibraryError(
                    "build.contact",
                    "cutter intersects current solid material",
                    "no material removed",
                    ["different explicit placement or extent"],
                )
        cls = BRepAlgoAPI_Fuse if effect == "add" else BRepAlgoAPI_Cut
        algorithm = operation(cls)
        if not algorithm.IsDone():
            raise LibraryError("build.boolean", "completed boolean operation", effect)
        result = cq.Shape.cast(algorithm.Shape())
        if not result.isValid() or len(result.Solids()) != 1:
            raise LibraryError(
                "build.boolean",
                "one valid solid",
                {"valid": result.isValid(), "solids": len(result.Solids())},
            )
        return propagate(result, algorithm, (left, right))
    except LibraryError:
        raise
    except Exception as exc:
        raise LibraryError(
            "build.boolean", "kernel operation completed", type(exc).__name__
        ) from None


def transformed(tracked, transform, *, instance_map=None):
    """Apply a supplied rigid/mirror transform and explicit instance relabeling."""
    try:
        import cadquery as cq
        from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

        algorithm = BRepBuilderAPI_Transform(_native(tracked.shape), transform, True)
        if not algorithm.IsDone():
            raise LibraryError(
                "build.transform", "completed rigid/mirror transform", None
            )
        result = propagate(cq.Shape.cast(algorithm.Shape()), algorithm, (tracked,))
        if instance_map is None:
            return result

        def remap(origin):
            key = (origin.feature, origin.instance)
            return Origin(
                origin.feature,
                instance_map.get(key, origin.instance),
                origin.port,
                origin.internal_role,
            )

        return TrackedShape(
            result.shape,
            tuple(
                FaceRecord(
                    r.face,
                    frozenset(map(remap, r.sources)),
                    frozenset(map(remap, r.ancestors)),
                )
                for r in result.faces
            ),
        )
    except LibraryError:
        raise
    except Exception as exc:
        raise LibraryError(
            "build.transform", "completed rigid/mirror transform", type(exc).__name__
        ) from None


def finish_modifier(tracked, algorithm, origin, selected_edges):
    """Read an already configured modifier's history, including corner vertices."""
    try:
        import cadquery as cq

        algorithm.Build()
        if not algorithm.IsDone():
            raise LibraryError(
                "build.modify", "completed edge operation", origin.feature
            )
        sources = []
        for edge in selected_edges:
            adjacent = [
                r for r in tracked.faces if any(_same(edge, e) for e in r.face.Edges())
            ]
            if not adjacent:
                raise LibraryError(
                    "build.modify.edges", "edge belonging to current part", None
                )
            sources.append((edge, adjacent))
            sources.extend((vertex, adjacent) for vertex in edge.Vertices())
        result = cq.Shape.cast(algorithm.Shape())
        if not result.isValid() or len(result.Solids()) != 1:
            raise LibraryError("build.modify", "one valid solid", origin.feature)
        return propagate(
            result, algorithm, (tracked,), operation=origin, edge_ancestry=sources
        )
    except LibraryError:
        raise
    except Exception as exc:
        raise LibraryError(
            "build.modify", "completed edge operation", type(exc).__name__
        ) from None


@dataclass(frozen=True)
class BuildResult:
    part: TrackedShape
    states: dict


def execute(graph, library):
    """Execute the authoritative Graph in material order using native history.

    Relation and constructor gaps fail explicitly. No alternate graph, guessed
    source, parameter repair or production fixture attribution is introduced.
    """
    from ..vec import Frame
    from .ports import PortContext
    from .resolve import ResolvedFeature, ResolvedInstance
    from .relations.placement import planar, surface, edge, kernel_for
    from .relations.edges.rule import for_feature
    from .relations._geometry import transform

    current = None
    states = {}
    for name in graph.order:
        feature = graph.features[name]
        spec = library.ops[feature.op]
        kernel = kernel_for(feature.op, library)
        context = PortContext(library, states, current)
        if spec.effect == "modify":
            selected = for_feature(feature, context)
            targets = (
                [
                    (s.edge, s.reference_face)
                    if s.reference_face is not None
                    else s.edge
                    for s in selected
                ]
                if feature.op == "chamfer"
                else [s.edge for s in selected]
            )
            current = finish_modifier(
                current,
                kernel.algorithm(current.shape, targets, feature.params),
                Origin(name, 0, None),
                [s.edge for s in selected],
            )
            states[name] = ResolvedFeature(
                name,
                feature.op,
                (
                    ResolvedInstance(
                        Frame.world(),
                        kernel.validate(feature.params),
                        kernel.ports(feature.params),
                    ),
                ),
            )
            continue
        dispatch = (
            surface
            if any("on_surface" in r for r in feature.relations)
            else edge
            if any("on_edge" in r for r in feature.relations)
            else planar
        )
        state = dispatch(feature, context)
        for i, item in enumerate(state.instances):
            live = PortContext(library, states, current)
            host = live.one(item.host_reference) if item.host_reference else None
            if item.target_reference:
                from .relations.up_to.hole import make as terminated_hole

                target = live.one(item.target_reference)
                local, bounds = terminated_hole(
                    item.parameters, item.frame, target, current, name, i
                )
                if any(abs(a - b) > 0.001 for a, b in zip(bounds, item.depth_bounds)):
                    raise LibraryError(
                        "build." + name + ".up_to",
                        "unchanged resolved target interval",
                        bounds,
                    )
            else:
                local = make_operator(library, feature.op, item.parameters, name, i)
            if dispatch is surface and feature.op in ("hole", "slot"):
                from .relations.on_surface.entry import complete_tracked

                local = complete_tracked(
                    local,
                    item.frame,
                    host,
                    current.shape,
                    Origin(name, i, None, "entry_extension"),
                )
            tool = transformed(local, transform(item.frame))
            if current is None:
                current = tool
                continue
            hosts = ([host] if host is not None else []) + [
                PortContext(library, states, current).one(ref)
                for ref in item.support_references
            ]
            for support in hosts:
                if support.role == "surface":
                    # Require contact with the selected current face, not only
                    # with some unrelated material elsewhere in the part.
                    try:
                        area = sum(
                            f.intersect(tool.shape).Area() for f in support.faces
                        )
                    except Exception as exc:
                        raise LibraryError(
                            "build." + name + ".host",
                            "completed current host contact",
                            type(exc).__name__,
                        ) from None
                    if area <= 0:
                        raise LibraryError(
                            "build." + name + ".host",
                            "positive-area contact with selected current host",
                            support.name,
                            ["different explicit placement"],
                        )
            current = boolean(current, tool, spec.effect)
            if feature.op == "slot":
                kernel.validate_result(current, name, i)
        states[name] = state
    return BuildResult(current, states)
