"""Native geometry utilities for relation rules; no host/intent selection."""

from functools import wraps
from ..errors import LibraryError
from ..types import Isometry


def native_boundary(path):
    def decorate(function):
        @wraps(function)
        def run(*args, **kwargs):
            try:
                return function(*args, **kwargs)
            except LibraryError:
                raise
            except Exception as error:
                raise LibraryError(
                    path, "completed native relation geometry", type(error).__name__
                ) from None

        return run

    return decorate


def transform(frame):
    """Local-to-world rigid transform, including reflected bases."""
    from OCP.gp import gp_Trsf

    f = Isometry.from_frame(frame)
    result = gp_Trsf()
    result.SetValues(
        f.x[0],
        f.y[0],
        f.z[0],
        f.origin[0],
        f.x[1],
        f.y[1],
        f.z[1],
        f.origin[1],
        f.x[2],
        f.y[2],
        f.z[2],
        f.origin[2],
    )
    return result


@native_boundary("relation.local_bounds")
def local_bounds(shape, frame):
    """Exact OCC surface bounds after inverse placement, not world-box corners.

    World-axis boxes projected into a rotated frame overestimate even a simple
    cylinder. Vertex-only bounds miss extrema of circular/spherical surfaces.
    """
    import cadquery as cq
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Transform

    move = BRepBuilderAPI_Transform(shape.wrapped, transform(frame).Inverted(), True)
    if not move.IsDone():
        raise LibraryError("relation.local_bounds", "completed inverse transform", None)
    result = cq.Shape.cast(move.Shape())
    box = result.BoundingBox()  # CadQuery 2.7 delegates to BRepBndLib.AddOptimal.
    return (box.xmin, box.ymin, box.zmin), (box.xmax, box.ymax, box.zmax)


def open_spans(part, frame, ends):
    """Resolve open slot ends along intrinsic X; closed ends stay untouched.

    Both-open slots span the current part. For one closed end the operation's
    origin remains its declared farthest point; no recentering or length input
    is fabricated. Physical sidewall admission remains a post-cut obligation.
    """
    if (
        not isinstance(ends, dict)
        or set(ends) != {"start", "end"}
        or any(value not in ("round", "open") for value in ends.values())
    ):
        raise LibraryError(
            "placement.ends",
            "explicit start/end round or open",
            ends,
            ["round", "open"],
        )
    if "open" not in ends.values():
        return {}
    lo, hi = local_bounds(part, frame)
    result = {}
    if ends["start"] == "open":
        result["span_start"] = lo[0]
    if ends["end"] == "open":
        result["span_end"] = hi[0]
    return result
