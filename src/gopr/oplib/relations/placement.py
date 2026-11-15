"""Resolve parsed feature decisions against current ports, without a new Graph.

Native range/boundary rules are called only when the explicit relation needs
them. Material admission and B-rep execution remain the builder's responsibility.
"""

from importlib import import_module
from ..errors import LibraryError
from ..graph import Reference
from ..resolve import ResolvedFeature, ResolvedInstance
from ..types import Isometry
from ...vec import Frame, add, sub, mul, dot, cross, norm
from .on_face.rule import frame as plane_frame, boundary_position
from .pattern_linear.rule import instances as linear_instances
from .pattern_polar.rule import instances as polar_instances
from .coaxial.rule import position as axis_position
from .mirror.rule import instances as mirror_instances, counterpart as mirror_support
from .through.rule import size as through_size
from ._geometry import open_spans
from .on_surface.rule import locate, feature_placement


def kernel_for(op, library):
    if op not in library.ops:
        raise LibraryError("resolve.op", "registered operator", op, library.ops)
    return import_module("gopr.oplib.ops." + op + ".kernel")


def _scoped(text, host, path):
    """Same-host constraints follow that host instance; other groups stay explicit."""
    ref = Reference.parse(text, path)
    if ref.node == host.reference.node and ref.instance is None:
        return f"{ref.node}[{host.reference.instance}].{ref.port}"
    return text


def _one(context, text, host, path, types=(), roles=()):
    return context.one(_scoped(text, host, path), types=types, roles=roles, path=path)


def _boundary(context, raw, host, path):
    from .edges.rule import from_selectors

    if isinstance(raw, str):
        text = _scoped(raw, host, path)
        ref = Reference.parse(text, path)
        if ref.node not in context.states:
            raise LibraryError(
                path, "already resolved feature", ref.node, context.states
            )
        definition = context.library.ops[context.states[ref.node].op].port(
            ref.port, path
        )
        selector = (
            text if definition["role"] == "edges" else {"between": [host.name, text]}
        )
    else:
        selector = {"between": [_scoped(s, host, path) for s in raw["between"]]}
    selected = from_selectors([selector], context, path=path)
    if len(selected) != 1:
        raise LibraryError(
            path, "one unambiguous boundary edge for a distance", len(selected)
        )
    return selected[0].edge


def _resolved(
    feature, context, relations, frame, params, host_reference, kernel, mirror=None
):
    if "up_to" not in relations:
        params = kernel.validate(params)
        return ResolvedInstance(frame, params, kernel.ports(params), host_reference)
    from .up_to.hole import resolve as terminate

    host = context.one(host_reference)
    target = _one(
        context,
        relations["up_to"]["face"],
        host,
        "features." + feature.id + ".up_to.face",
    )
    if mirror is not None:
        target = mirror_support(
            context, target, mirror, "features." + feature.id + ".mirror.target"
        )
    result, ports = terminate(params, frame, target)
    return ResolvedInstance(
        frame, params, ports, host_reference, (), target.name, result.depth_bounds
    )


def edge(feature, context):
    from .on_edge.rule import placement as edge_placement

    path = "features." + feature.id + ".on_edge"
    relations = {next(iter(r)): next(iter(r.values())) for r in feature.relations}
    if "on_edge" not in relations or set(relations) - {"on_edge", "mirror"}:
        raise LibraryError(
            path,
            "implemented on_edge placement and optional mirror",
            list(relations),
            ["on_edge", "mirror"],
        )
    op = context.library.ops[feature.op]
    kernel = kernel_for(feature.op, context.library)
    value = relations["on_edge"]
    left, right = value["edge"]["between"]
    result = []
    reflected = []
    for first in context.bind(
        left, types=("plane",), roles=("surface",), path=path + ".edge.between[0]"
    ):
        second = _one(
            context, right, first, path + ".edge.between[1]", ("plane",), ("surface",)
        )
        frame, length = edge_placement(
            first, second, context.current, effect=op.effect, at=value["at"], path=path
        )
        params = dict(feature.params)
        if feature.op == "step":
            params.setdefault("length", length)
        params = kernel.validate(params)
        result.append(
            ResolvedInstance(
                frame, params, kernel.ports(params), first.name, (second.name,)
            )
        )
        if "mirror" in relations:
            from .edges.rule import between
            from ._geometry import native_boundary

            plane = _one(
                context,
                relations["mirror"]["plane"],
                first,
                path + ".mirror.plane",
                ("plane",),
            ).geometry
            a = mirror_support(context, first, plane, path + ".mirror.first")
            b = mirror_support(context, second, plane, path + ".mirror.second")
            # Validate the reflected corner's material role as well as ports.
            edge_placement(
                a, b, context.current, effect=op.effect, path=path + ".mirror"
            )
            pose = frame.mirrored(plane)

            @native_boundary(path + ".mirror.at")
            def check_position():
                import cadquery as cq

                shared = between(a.faces, b.faces, path + ".mirror.edge")[0]
                if shared.distance(cq.Vertex.makeVertex(*pose.origin)) > 0.001:
                    raise LibraryError(
                        path + ".mirror.at",
                        "reflected origin on actual finite host edge",
                        pose.origin,
                    )

            check_position()
            reflected.append(
                ResolvedInstance(
                    pose, dict(params), kernel.ports(params), a.name, (b.name,)
                )
            )
    return ResolvedFeature(feature.id, feature.op, tuple(result + reflected))


def planar(feature, context):
    """Base/on_face Graph dispatch, including instance following and range rules.

    Unimplemented relation paths reject explicitly; they are never ignored.
    Returned local ports correspond to each instance's own resolved dimensions.
    """
    path = "features." + feature.id
    op = context.library.ops[feature.op]
    kernel = kernel_for(feature.op, context.library)
    relations = {}
    for item in feature.relations:
        name = next(iter(item))
        if name in relations:
            raise LibraryError(path + ".relations", "one decision per relation", name)
        relations[name] = item[name]
    if not relations:
        if op.effect != "add":
            raise LibraryError(
                path + ".relations", "placement for a non-base feature", feature.op
            )
        params = kernel.validate(dict(feature.params))
        return ResolvedFeature(
            feature.id,
            feature.op,
            (
                ResolvedInstance(
                    Isometry.from_frame(Frame.world()), params, kernel.ports(params)
                ),
            ),
        )
    allowed = {
        "on_face",
        "coaxial",
        "through",
        "up_to",
        "pattern_linear",
        "pattern_polar",
        "mirror",
    }
    if "on_face" not in relations or set(relations) - allowed:
        raise LibraryError(
            path + ".relations",
            "implemented planar relation path",
            list(relations),
            sorted(allowed),
        )
    if "on_face" not in op.placements or op.effect not in ("add", "cut"):
        raise LibraryError(
            path + ".relations.on_face",
            "operation accepting planar placement",
            feature.op,
        )
    placement = relations["on_face"]
    instances = []
    reflected = []
    for host in context.bind(
        placement["face"], types=("plane",), path=path + ".on_face.face"
    ):
        at = placement.get("at")
        references = None
        axis = None
        if "coaxial" in relations:
            axis = _one(
                context,
                relations["coaxial"]["axis"],
                host,
                path + ".coaxial.axis",
                ("axis",),
            ).geometry
        polar = relations.get("pattern_polar")
        polar_axis = None
        if polar is not None:
            if at is not None or axis is not None:
                raise LibraryError(
                    path + ".on_face.at",
                    "omit at/coaxial when polar determines position",
                    at,
                    ["pattern_polar axis + pcd"],
                )
            if "pcd" not in polar:
                raise LibraryError(
                    path + ".pattern_polar.pcd",
                    "explicit nonnegative pitch-circle diameter on a plane",
                    None,
                )
            polar_axis = _one(
                context, polar["axis"], host, path + ".pattern_polar.axis", ("axis",)
            ).geometry
            center = axis_position(
                host.geometry, polar_axis, path + ".pattern_polar.axis"
            )
            delta = sub(
                add(center, mul(host.geometry.u, polar["pcd"] / 2)),
                host.geometry.origin,
            )
            at = [dot(delta, host.geometry.u), dot(delta, host.geometry.v)]
        if isinstance(at, dict):
            if axis is not None:
                raise LibraryError(
                    path + ".on_face.at", "omit at when coaxial determines position", at
                )
            if host.role == "datum":
                if any(not isinstance(r, str) for r in at["from"]):
                    raise LibraryError(
                        path + ".on_face.at.from",
                        "plane references on a datum",
                        at["from"],
                    )
                references = [
                    _one(
                        context, r, host, path + ".on_face.at.from", ("plane",)
                    ).geometry
                    for r in at["from"]
                ]
            else:
                edges = [
                    _boundary(context, r, host, f"{path}.on_face.at.from[{i}]")
                    for i, r in enumerate(at["from"])
                ]
                point = boundary_position(
                    host, edges, at["offset"], path + ".on_face.at"
                )
                delta = sub(point, host.geometry.origin)
                at = [dot(delta, host.geometry.u), dot(delta, host.geometry.v)]
        params = dict(feature.params)
        if feature.op == "groove":
            if axis is None:
                raise LibraryError(
                    path + ".coaxial",
                    "explicit axis for an end-face groove",
                    None,
                    ["coaxial"],
                )
            params["mode"] = "endface"
        symmetric = placement["symmetric"]
        # Symmetric growth centers the actual intrinsic normal interval. This
        # also handles bodies whose local bounds start below zero (e.g. rod).
        lo = hi = None
        if symmetric:
            lo, hi = kernel.bbox(params)
        f = plane_frame(
            host.geometry,
            effect=op.effect,
            role=host.role,
            at=at,
            axis=axis,
            references=references,
            angle=placement["angle"],
            flip=placement["flip"],
            symmetric=symmetric,
            span=None if hi is None else hi[2] - lo[2],
            path=path + ".on_face",
        )
        if symmetric:
            f = Isometry(sub(f.origin, mul(f.z, lo[2])), f.x, f.y, f.z)
        frames = (
            linear_instances(f, host.geometry, relations["pattern_linear"])
            if "pattern_linear" in relations
            else (f,)
        )
        if polar is not None:
            frames = polar_instances(
                f,
                polar_axis,
                polar,
                handedness=Isometry.from_frame(host.frame).handedness,
            )
        instances.extend((pose, params, host.name, None) for pose in frames)
        if "mirror" in relations:
            plane = _one(
                context,
                relations["mirror"]["plane"],
                host,
                path + ".mirror.plane",
                ("plane",),
            ).geometry
            opposite = mirror_support(context, host, plane, path + ".mirror.host")
            reflected.extend(
                (pose, params, opposite.name, plane)
                for pose in mirror_instances(frames, plane)[len(frames) :]
            )
    resolved = []
    for f, raw, host_reference, mirror in instances + reflected:
        params = dict(raw)
        if "through" in relations:
            if context.current is None:
                raise LibraryError(
                    path + ".through", "current part for extent resolution", None
                )
            field = op.extents.get("through")
            if field != "depth":
                raise LibraryError(
                    path + ".through", "declared planar depth extent", field
                )
            params[field] = through_size(
                context.current.shape, f, axis="z", anchor="start"
            )
        if feature.op == "slot" and "open" in params["ends"].values():
            if context.current is None:
                raise LibraryError(
                    path + ".on_face", "current part for open slot range", None
                )
            params.update(open_spans(context.current.shape, f, params["ends"]))
        resolved.append(
            _resolved(
                feature, context, relations, f, params, host_reference, kernel, mirror
            )
        )
    return ResolvedFeature(feature.id, feature.op, tuple(resolved))


def _surface_zero(host, context):
    """Use the declared local frame, never the native surface's arbitrary seam.

    Ordinary axial ports use intrinsic X (the cylinder's plane_x normal).
    Rod segments follow the XZ path with fixed Y; their local transverse X is
    Y cross tangent, the same basis declared for the rod end plane.
    """
    state = context.states[host.reference.node]
    instance = state.instances[host.reference.instance]
    local = instance.ports[host.reference.port]
    direction = cross((0, 1, 0), local.dir) if state.op == "rod" else (1, 0, 0)
    return host.frame.vector(direction)


def surface(feature, context):
    """Resolve on_surface Graph decisions against current, issued host ports.

    This resolves coordinates and intrinsic sizes. Actual cutter construction,
    entry admission and native provenance remain execution responsibilities.
    """
    path = "features." + feature.id
    op = context.library.ops[feature.op]
    kernel = kernel_for(feature.op, context.library)
    relations = {}
    for item in feature.relations:
        name = next(iter(item))
        if name in relations:
            raise LibraryError(path + ".relations", "one decision per relation", name)
        relations[name] = item[name]
    allowed = {
        "on_surface",
        "through",
        "up_to",
        "pattern_linear",
        "pattern_polar",
        "mirror",
    }
    if "on_surface" not in relations or set(relations) - allowed:
        raise LibraryError(
            path + ".relations",
            "implemented surface relation path",
            list(relations),
            sorted(allowed),
        )
    if "on_surface" not in op.placements:
        raise LibraryError(
            path + ".relations.on_surface",
            "operation accepting surface placement",
            feature.op,
        )
    placement = relations["on_surface"]
    instances = []
    reflected = []
    for host in context.bind(
        placement["face"],
        types=("cylface", "coneface"),
        roles=("surface",),
        path=path + ".on_surface.face",
    ):
        value = placement["station"]
        from_plane = None
        if isinstance(value, dict):
            from_plane = _one(
                context,
                value["from"],
                host,
                path + ".on_surface.station.from",
                ("plane", "axis"),
                ("surface", "axis"),
            ).geometry
        location = locate(
            host.geometry,
            value,
            from_plane=from_plane,
            zero_direction=_surface_zero(host, context),
            angle=placement["angle"],
            handedness=Isometry.from_frame(host.frame).handedness,
        )
        frame, params = feature_placement(
            feature.op, feature.params, host.geometry, location
        )
        frames = (
            linear_instances(frame, host.geometry, relations["pattern_linear"])
            if "pattern_linear" in relations
            else (frame,)
        )
        if "pattern_polar" in relations:
            polar = relations["pattern_polar"]
            axis = _one(
                context, polar["axis"], host, path + ".pattern_polar.axis", ("axis",)
            ).geometry
            if "pcd" in polar:
                raise LibraryError(
                    path + ".pattern_polar.pcd",
                    "omit pcd on a surface; radius comes from the host",
                    polar["pcd"],
                )
            if (
                norm(cross(axis.dir, host.geometry.dir)) > 1e-6
                or norm(
                    cross(sub(axis.origin, host.geometry.origin), host.geometry.dir)
                )
                > 0.001
            ):
                raise LibraryError(
                    path + ".pattern_polar.axis",
                    "axis coincident with the selected surface axis",
                    polar["axis"],
                )
            frames = polar_instances(
                frame,
                axis,
                polar,
                handedness=Isometry.from_frame(host.frame).handedness,
            )
        instances.extend((f, params, host.name, None) for f in frames)
        if "mirror" in relations:
            plane = _one(
                context,
                relations["mirror"]["plane"],
                host,
                path + ".mirror.plane",
                ("plane",),
            ).geometry
            opposite = mirror_support(context, host, plane, path + ".mirror.host")
            reflected.extend(
                (f, params, opposite.name, plane)
                for f in mirror_instances(frames, plane)[len(frames) :]
            )
    resolved = []
    for frame, raw, host_reference, mirror in instances + reflected:
        params = dict(raw)
        if "through" in relations:
            if context.current is None:
                raise LibraryError(
                    path + ".through", "current part for extent resolution", None
                )
            field = op.extents.get("through")
            contract = {
                "hole": ("depth", "z", "start"),
                "slot": ("depth", "z", "start"),
                "flat": ("length", "y", "center"),
                "spline": ("length", "z", "start"),
            }.get(feature.op)
            if contract is None or contract[0] != field:
                raise LibraryError(
                    path + ".through", "declared intrinsic extent contract", field
                )
            params[field] = through_size(
                context.current.shape, frame, axis=contract[1], anchor=contract[2]
            )
        if feature.op == "slot" and "open" in params["ends"].values():
            params.update(open_spans(context.current.shape, frame, params["ends"]))
        resolved.append(
            _resolved(
                feature,
                context,
                relations,
                frame,
                params,
                host_reference,
                kernel,
                mirror,
            )
        )
    return ResolvedFeature(feature.id, feature.op, tuple(resolved))
