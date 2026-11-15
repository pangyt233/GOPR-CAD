"""Append reflected copies, retaining the complete orthonormal frame basis."""

from ....vec import Plane, Frame, CylFace, sub, norm, dot, cross, add, mul
from ...types import ConeFace, SphereFace, TorusFace, RevolvedCircleFace
from ...types import Isometry
from ...errors import LibraryError


def instances(originals, plane):
    if not isinstance(plane, Plane):
        raise LibraryError(
            "mirror.plane",
            "resolved plane port",
            getattr(plane, "kind", None),
            ["plane"],
        )
    frames = tuple(Isometry.from_frame(f) for f in originals)
    if not frames:
        raise LibraryError("mirror.instances", "one or more source instance frames", [])
    return frames + tuple(f.mirrored(plane) for f in frames)


def counterpart(context, source, plane, path="mirror.host"):
    """Resolve the explicitly reflected support within its original instance.

    Candidate identities come from declared ports and native current-face
    provenance. Analytic equality only checks the requested reflection; it
    never invents a face origin or selects a different feature/instance.
    """
    reflection = Isometry.from_frame(Frame.world()).mirrored(plane)
    expected = source.geometry.moved(reflection)

    def matches(actual):
        if type(actual) is not type(expected):
            return False
        if isinstance(actual, Plane):
            oriented = norm(sub(actual.normal, expected.normal)) <= 1e-6
            if source.role == "datum":
                oriented = oriented or norm(add(actual.normal, expected.normal)) <= 1e-6
            return (
                oriented
                and abs(dot(sub(actual.origin, expected.origin), expected.normal))
                <= 0.001
            )
        if isinstance(actual, SphereFace):
            return (
                actual.convex == expected.convex
                and norm(sub(actual.center, expected.center)) <= 0.001
                and abs(actual.radius - expected.radius) <= 0.001
            )
        if isinstance(actual, (TorusFace, RevolvedCircleFace)):
            return (
                getattr(actual, "convex", None) == getattr(expected, "convex", None)
                and norm(sub(actual.origin, expected.origin)) <= 0.001
                and norm(cross(actual.dir, expected.dir)) <= 1e-6
                and abs(actual.major_radius - expected.major_radius) <= 0.001
                and abs(actual.minor_radius - expected.minor_radius) <= 0.001
            )
        if isinstance(actual, (CylFace, ConeFace)):
            if actual.convex != expected.convex:
                return False
            if norm(cross(actual.dir, expected.dir)) > 1e-6:
                return False
            if norm(cross(sub(actual.origin, expected.origin), expected.dir)) > 0.001:
                return False
            if isinstance(actual, CylFace):
                return abs(actual.radius - expected.radius) <= 0.001
            # Compare the explicit supporting conical surface. Finite current
            # patches are checked by native contact/entry admission afterward;
            # mirroring a local feature need not mirror the entire host length.
            for t, r in ((actual.t0, actual.r0), (actual.t1, actual.r1)):
                coordinate = dot(
                    sub(add(actual.origin, mul(actual.dir, t)), expected.origin),
                    expected.dir,
                )
                radius = expected.r0 + (expected.r1 - expected.r0) * (
                    coordinate - expected.t0
                ) / (expected.t1 - expected.t0)
                if abs(r - radius) > 0.001:
                    return False
            return True
        raise LibraryError(
            path,
            "declared reflected surface or datum support",
            expected.kind,
            [
                "plane",
                "cylface",
                "coneface",
                "sphereface",
                "torusface",
                "revolvedcircleface",
            ],
        )

    r = source.reference
    state = context.states[r.node]
    options = []
    available = []
    for name in state.instances[r.instance].ports:
        text = f"{r.node}[{r.instance}].{name}"
        try:
            bound = context.one(
                text, types=(expected.kind,), roles=(source.role,), path=path
            )
        except LibraryError:
            continue
        available.append(bound.name)
        if matches(bound.geometry):
            options.append(bound)
    if len(options) != 1:
        raise LibraryError(
            path,
            "one surviving reflected support in the same host instance",
            [o.name for o in options],
            available or ["no surviving support of this type in the host instance"],
        )
    return options[0]
