"""Deterministic through size from the current part and the declared frame.

Axial start/center semantics are supplied from the operation's intrinsic
coordinate contract. This function does not move the entry or reverse it.
"""

from math import isfinite
from ...errors import LibraryError
from .._geometry import local_bounds


def size(part, frame, *, axis, anchor):
    if axis not in ("x", "y", "z"):
        raise LibraryError("through.axis", "intrinsic size axis", axis, ["x", "y", "z"])
    if anchor not in ("start", "center"):
        raise LibraryError(
            "through.anchor", "intrinsic size anchor", anchor, ["start", "center"]
        )
    lo, hi = local_bounds(part, frame)
    i = "xyz".index(axis)
    value = hi[i] if anchor == "start" else 2 * max(abs(lo[i]), abs(hi[i]))
    if not isfinite(value) or value <= 1e-9:
        raise LibraryError(
            "through.extent",
            "positive extent of current material along the declared direction",
            {"axis": axis, "range": [lo[i], hi[i]]},
            ["different explicit placement"],
        )
    return value
