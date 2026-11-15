"""Exact hole termination with public ports consistent with the actual boundary."""

from ....vec import Plane, sub, dot, mul
from ...errors import LibraryError
from ...ops.hole import kernel
from .rule import at_port, traced
from .._geometry import native_boundary


def resolve(params, frame, target):
    if params.get("bottom", "flat") != "flat":
        raise LibraryError(
            "up_to.bottom",
            "target termination without an additional drill tip",
            params["bottom"],
            ["flat"],
        )
    result = at_port(kernel.bore_profile(params), frame, target)
    # Validation uses the shortest actual bore depth. A head may not overtake
    # any bore termination; this does not assign that value to Graph depth.
    kernel.validate({**params, "depth": result.depth_bounds[0]})
    ports = kernel.ports({**params, "depth": result.depth_bounds[1]})
    ports.pop("floor", None)
    if isinstance(target.geometry, Plane):
        plane = target.geometry
        axes = (frame.x, frame.y, frame.z)
        local = lambda v: tuple(dot(v, a) for a in axes)
        n, u, v = local(plane.normal), local(plane.u), local(plane.v)
        intercept = dot(plane.normal, sub(plane.origin, frame.origin)) / n[2]
        if n[2] > 0:
            n, v = mul(n, -1), mul(v, -1)
        ports["floor"] = Plane((0, 0, intercept), n, u, v)
    return result, ports


@native_boundary("up_to.hole")
def make(params, frame, target, current, feature, instance):
    import cadquery as cq
    from ...build import Origin, FaceRecord, seed, boolean
    from ...ops._common import InternalFace

    result, ports = resolve(params, frame, target)
    prior = []
    if target.role == "datum":
        # Analytic reference is ancestry only, not an invented physical face.
        prior = [
            frozenset(
                [
                    Origin(
                        target.reference.node,
                        target.reference.instance,
                        target.reference.port,
                    )
                ]
            )
        ]
    else:
        for face in target.faces:
            records = [r for r in current.faces if r.face.isSame(face)]
            prior.append(frozenset(s for r in records for s in r.sources | r.ancestors))
    terminal = (
        Origin(feature, instance, "floor")
        if "floor" in ports
        else Origin(feature, instance, None, "termination")
    )
    tool = traced(
        result,
        wall_origin=Origin(feature, instance, "wall"),
        cap_origin=Origin(feature, instance, None, "entry_cap"),
        termination_origin=terminal,
        target_sources=prior,
    )
    if params.get("head", "none") != "none":
        head_params = {**params, "depth": result.depth_bounds[0]}
        shape, names = kernel.head_with_ports(head_params)
        records = []
        for name, faces in names.items():
            origin = (
                Origin(feature, instance, None, name.role)
                if isinstance(name, InternalFace)
                else Origin(feature, instance, name)
            )
            records.extend(FaceRecord(f, frozenset([origin])) for f in faces)
        head = seed(shape, records)
        _, radius, _ = kernel._head(head_params)
        section = cq.Face.makeFromWires(
            cq.Wire.makeCircle(radius, cq.Vector(), cq.Vector(0, 0, 1))
        )
        limit = at_port(section, frame, target)
        if shape.cut(limit.shape).Volume(1e-9) > 1e-9:
            raise LibraryError(
                "up_to.head",
                "entire explicit head seat before the selected target",
                params["head"],
            )
        tool = boolean(tool, head, "add")
    return tool, result.depth_bounds
