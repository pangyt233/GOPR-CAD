"""Surface station and radial coordinates from explicitly resolved references.

This supplies placement geometry, not material-entry or footprint admission.
In particular a tangent-plane cutter is not assumed to open every curved host.
"""

from dataclasses import dataclass
from math import isfinite, cos, sin, radians
from ....vec import Plane, Axis, CylFace, add, sub, mul, dot, cross, norm, unit
from ...types import ConeFace, Isometry
from ...errors import LibraryError
from ...spec import validate_value
from .._common import spec


@dataclass(frozen=True)
class SurfaceLocation:
    center: tuple
    point: tuple
    axis: tuple
    radial: tuple
    radius: float
    side: str
    handedness: int

    def axial_frame(self):
        """Station is the axial origin; angular reference rotates with the host."""
        return Isometry(
            self.center,
            self.radial,
            mul(cross(self.axis, self.radial), self.handedness),
            self.axis,
        )

    def radial_frame(self, *, longitudinal):
        z = mul(self.radial, -1 if self.side == "external" else 1)
        if longitudinal == "x":
            x = self.axis
            y = mul(cross(z, x), self.handedness)
        elif longitudinal == "y":
            y = self.axis
            x = mul(cross(y, z), self.handedness)
        else:
            raise LibraryError(
                "on_surface.longitudinal",
                "declared intrinsic longitudinal axis",
                longitudinal,
                ["x", "y"],
            )
        return Isometry(self.point, x, y, z)


def feature_placement(op, params, face, location):
    """Map the approved intrinsic Op coordinates to an explicit surface location.

    Location already contains a resolved angular reference and station. This
    function does not choose either reference or certify physical admission.
    Extents are resolved afterward in the returned intrinsic frame.
    """
    radial = {"hole": "x", "slot": "x", "flat": "y"}
    axial = ("groove", "thread", "spline")
    if op not in (*radial, *axial):
        raise LibraryError(
            "on_surface.op",
            "operation accepting surface placement",
            op,
            (*radial, *axial),
        )
    if not isinstance(face, (CylFace, ConeFace)):
        raise LibraryError(
            "on_surface.face",
            "cylinder or cone host",
            getattr(face, "kind", None),
            ["cylface", "coneface"],
        )
    if op in ("flat", *axial) and not isinstance(face, CylFace):
        raise LibraryError(
            "on_surface.face",
            "constant-radius cylindrical host for " + op,
            face.kind,
            ["cylface"],
        )
    if op == "flat" and not face.convex:
        # The existing flat kernel is a chord cut from the outside of a
        # cylinder (+Z radially inward), not a bore-wall milling operation.
        raise LibraryError(
            "on_surface.face",
            "external cylinder for the radially inward flat kernel",
            "internal cylinder",
            ["convex cylindrical surface"],
        )
    values = {}
    if op in ("flat", "groove", "thread"):
        values["radius"] = location.radius
    if op == "groove":
        values["mode"] = location.side
    if op in ("thread", "spline"):
        values["side"] = location.side
    if op == "spline":
        values["host_d"] = 2 * location.radius
    overlap = set(params) & set(values)
    if overlap:
        raise LibraryError(
            "on_surface.params",
            "omit fields determined by the selected host",
            sorted(overlap),
            ["omit " + key for key in sorted(overlap)],
        )
    result = dict(params)
    result.update(values)
    frame = (
        location.radial_frame(longitudinal=radial[op])
        if op in radial
        else location.axial_frame()
    )
    return frame, result


def station(face, value, *, from_plane=None):
    if not isinstance(face, (CylFace, ConeFace)):
        raise LibraryError(
            "on_surface.face",
            "resolved cylinder or cone port",
            getattr(face, "kind", None),
            ["cylface", "coneface"],
        )
    value = validate_value(
        value, spec("on_surface").params["station"], "on_surface.station"
    )
    if value == "middle":
        return (face.t0 + face.t1) / 2
    # The existing axis port can explicitly identify a curved-mouth endpoint;
    # it does not create a fictitious physical face or choose an endpoint.
    if isinstance(from_plane, Axis):
        valid = (
            norm(cross(from_plane.dir, face.dir)) <= 1e-6
            and norm(cross(sub(from_plane.origin, face.origin), face.dir)) <= 0.001
        )
    elif isinstance(from_plane, Plane):
        valid = norm(cross(from_plane.normal, face.dir)) <= 1e-6
    else:
        valid = False
    if not valid:
        raise LibraryError(
            "on_surface.station.from",
            "perpendicular end plane or collinear axis origin at an endpoint",
            getattr(from_plane, "kind", None),
            ["end plane", "coincident axis endpoint"],
        )
    at = dot(sub(from_plane.origin, face.origin), face.dir)
    near_start = abs(at - face.t0) <= 0.001
    near_end = abs(at - face.t1) <= 0.001
    if near_start == near_end:
        raise LibraryError(
            "on_surface.station.from",
            "one unambiguous endpoint of the host interval",
            at,
            [face.t0, face.t1],
        )
    # End-face normal alone is insufficient: a bore floor's material normal
    # points toward the bore. Distance is measured into the selected interval.
    t = face.t0 + value["distance"] if near_start else face.t1 - value["distance"]
    if t < face.t0 or t > face.t1:
        raise LibraryError(
            "on_surface.station.distance",
            "distance within the host interval",
            value["distance"],
            [f"0 <= distance <= {face.t1 - face.t0}"],
        )
    return t


def locate(face, value, *, zero_direction, angle=0, handedness=1, from_plane=None):
    t = station(face, value, from_plane=from_plane)
    if handedness not in (-1, 1) or isinstance(handedness, bool):
        raise LibraryError(
            "on_surface.handedness",
            "resolved host basis handedness",
            handedness,
            [-1, 1],
        )
    if (
        isinstance(angle, bool)
        or not isinstance(angle, (int, float))
        or not isfinite(angle)
    ):
        raise LibraryError("on_surface.angle", "finite angle in degrees", angle)
    if (
        not isinstance(zero_direction, (tuple, list))
        or len(zero_direction) != 3
        or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v)
            for v in zero_direction
        )
    ):
        raise LibraryError(
            "on_surface.zero_direction",
            "explicit finite direction from the host basis",
            zero_direction,
        )
    if norm(zero_direction) < 1e-9 or abs(dot(zero_direction, face.dir)) > 1e-6 * norm(
        zero_direction
    ):
        raise LibraryError(
            "on_surface.zero_direction",
            "nonzero direction perpendicular to host axis",
            zero_direction,
        )
    u = unit(zero_direction)
    v = mul(cross(face.dir, u), handedness)
    a = radians(angle)
    radial = add(mul(u, cos(a)), mul(v, sin(a)))
    radius = face.radius if isinstance(face, CylFace) else face.radius_at(t)
    if radius <= 0:
        raise LibraryError(
            "on_surface.station", "nonzero radius for radial placement", t
        )
    center = add(face.origin, mul(face.dir, t))
    return SurfaceLocation(
        center,
        add(center, mul(radial, radius)),
        face.dir,
        radial,
        radius,
        "external" if face.convex else "internal",
        handedness,
    )
