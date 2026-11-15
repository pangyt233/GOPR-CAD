"""Compile structural geometry and annotate threads on verified cylindrical hosts."""

import math
from gopr.oplib.errors import LibraryError
from gopr.oplib.ports import PortContext, BoundPort
from gopr.oplib.build import (
    BuildResult,
    Origin,
    finish_modifier,
    make_operator,
    transformed,
    boolean,
)
from gopr.vec import dot, sub, norm, cross

PROFILES = ("exact", "structural")


def profile(value):
    if value not in PROFILES:
        raise ValueError("geometry_profile must be exact or structural")
    return value


class StructuralPorts(PortContext):
    def _bind(self, ref, path, types, roles):
        feature = self.states[ref.node]
        if feature.op != "thread":
            return super()._bind(ref, path, types, roles)
        item = feature.instances[ref.instance]
        if ref.port == "root":
            raise LibraryError(
                path,
                "EXACT_GEOMETRY_REQUIRED: thread root is not a structural surface",
                ref.port,
                ["use exact in a separate precision experiment"],
            )
        role = "axis" if ref.port == "axis" else "datum"
        geometry = item.ports[ref.port].moved(item.frame)
        if (types and geometry.kind not in types) or (roles and role not in roles):
            raise LibraryError(
                path,
                "structural thread axis or datum, never a physical tooth face",
                ref.port,
                ["reference an actual host face"],
            )
        return BoundPort(ref, geometry, role, item.frame, ())


def cylindrical_bands(face):
    """Complete axial bands on one analytic cylinder, excluding trimmed rims.

    Bound each non-seam trimming curve in cylinder UV. Between those ranges
    topology cannot change; one face classification establishes the whole
    periodic band. No tessellation or axial/azimuthal ray sampling is used.
    """
    from OCP.BRep import BRep_Tool
    from OCP.BRepTools import BRepTools
    from OCP.BRepAdaptor import BRepAdaptor_Curve2d
    from OCP.Bnd import Bnd_Box2d
    from OCP.BndLib import BndLib_Add2dCurve
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN
    from OCP.gp import gp_Pnt2d

    u0, u1, v0, v1 = BRepTools.UVBounds_s(face.wrapped)
    if abs(u1 - u0 - 2 * math.pi) > 1e-6:
        return []
    boundaries = []
    for edge in face.Edges():
        if BRep_Tool.IsClosed_s(edge.wrapped, face.wrapped):
            continue
        curve = BRepAdaptor_Curve2d(edge.wrapped, face.wrapped)
        box = Bnd_Box2d()
        BndLib_Add2dCurve.AddOptimal_s(
            curve.Curve(), curve.FirstParameter(), curve.LastParameter(), 1e-7, box
        )
        _, lo, _, hi = box.Get()
        boundaries.append((max(v0, lo), min(v1, hi)))
    bands = []
    cursor = v0
    for lo, hi in sorted(boundaries):
        if lo > cursor + 1e-6:
            bands.append((cursor, lo))
        cursor = max(cursor, hi)
    if v1 > cursor + 1e-6:
        bands.append((cursor, v1))
    return [
        (lo, hi)
        for lo, hi in bands
        if BRepClass_FaceClassifier(
            face.wrapped, gp_Pnt2d((u0 + u1) / 2, (lo + hi) / 2), 1e-7
        ).State()
        == TopAbs_IN
    ]


def annotate_thread(name, index, item, context):
    """Prove the selected host contains this complete, unbroken axial band.

    Restrict to complete cylindrical strips. Interrupted or noncylindrical
    surfaces are explicitly unsupported, not silently credited from a bbox.
    """
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.GeomAbs import GeomAbs_Cylinder

    host = context.one(item.host_reference, types=("cylface",), roles=("surface",))
    p = item.parameters
    origin, axis = item.frame.origin, item.frame.z
    if (
        norm(cross(axis, host.geometry.dir)) > 1e-6
        or norm(cross(sub(origin, host.geometry.origin), axis)) > 0.001
    ):
        raise LibraryError(
            "build." + name + ".host",
            "thread axis coincides with selected host",
            item.host_reference,
        )
    intervals = []
    for face in host.faces:
        ad = BRepAdaptor_Surface(face.wrapped)
        if ad.GetType() != GeomAbs_Cylinder:
            continue
        cylinder = ad.Cylinder()
        direction = cylinder.Axis().Direction()
        location = cylinder.Axis().Location()
        d = (direction.X(), direction.Y(), direction.Z())
        loc = (location.X(), location.Y(), location.Z())
        if abs(cylinder.Radius() - p["radius"]) > 0.001 or norm(cross(axis, d)) > 1e-6:
            continue
        base = dot(sub(loc, origin), axis)
        sign = dot(d, axis)
        for lo, hi in cylindrical_bands(face):
            intervals.append(sorted((base + sign * lo, base + sign * hi)))
    end = 0.0
    for lo, hi in sorted(intervals):
        if hi < end - 0.001:
            continue
        if lo > end + 0.001:
            break
        end = max(end, hi)
    if end < p["length"] - 0.001:
        raise LibraryError(
            "build." + name + ".length",
            "structural profile requires a surviving complete cylindrical host band covering [0,length]",
            {"length": p["length"], "covered_to": end},
            [
                "revise explicit placement if outside host; interrupted thread hosts require separate exact evaluation"
            ],
        )
    return {
        "feature": name,
        "instance": index,
        "host": item.host_reference,
        "side": p["side"],
        "radius": p["radius"],
        "pitch": p["pitch"],
        "length": p["length"],
        "hand": "RH" if item.frame.handedness > 0 else "LH",
        "origin": list(origin),
        "axis": list(axis),
        "material_delta": 0.0,
        "representation": "host_envelope_annotation",
        "host_verified": True,
        "tooth_geometry": "NOT_EVALUATED",
    }


def execute_structural(graph, library):
    """Execute the authoritative Graph in material order using native history.

    Relation and constructor gaps fail explicitly. No alternate graph, guessed
    source, parameter repair or production fixture attribution is introduced.
    """
    from gopr.vec import Frame

    PortContext = StructuralPorts
    from gopr.oplib.resolve import ResolvedFeature, ResolvedInstance
    from gopr.oplib.relations.placement import planar, surface, edge, kernel_for
    from gopr.oplib.relations.edges.rule import for_feature
    from gopr.oplib.relations._geometry import transform

    current = None
    states = {}
    annotations = []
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
        if feature.op == "thread":
            for i, item in enumerate(state.instances):
                annotations.append(annotate_thread(name, i, item, context))
            states[name] = state
            continue
        for i, item in enumerate(state.instances):
            live = PortContext(library, states, current)
            host = live.one(item.host_reference) if item.host_reference else None
            if item.target_reference:
                from gopr.oplib.relations.up_to.hole import make as terminated_hole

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
                from gopr.oplib.relations.on_surface.entry import complete_tracked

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
    # Later cuts may remove a previously verified thread host. Recheck final
    # surviving source faces; annotation alone must never certify delivery.
    final_context = PortContext(library, states, current)
    for annotation in annotations:
        item = states[annotation["feature"]].instances[annotation["instance"]]
        annotate_thread(
            annotation["feature"], annotation["instance"], item, final_context
        )
    return BuildResult(current, states), annotations
