"""Linear/grid instance frames in the explicitly resolved host coordinates."""

from ....vec import Plane, CylFace, add, mul, unit, norm
from ...types import Isometry
from ...errors import LibraryError
from .._common import parameters


def instances(seed, host, p):
    p = parameters("pattern_linear", p)
    count, spacing, direction = p["count"], p["spacing"], p.get("direction")
    grid = isinstance(count, list)
    if grid != isinstance(spacing, list):
        raise LibraryError(
            "pattern_linear.spacing",
            "same dimensionality as count",
            spacing,
            ["scalar count + scalar spacing", "two counts + two spacings"],
        )
    if grid:
        if not isinstance(host, Plane) or direction is not None:
            raise LibraryError(
                "pattern_linear.direction",
                "2D grid uses the plane u/v axes",
                direction,
                ["omit direction for a plane grid"],
            )
        axes = (host.u, host.v)
    else:
        count, spacing = [count], [spacing]
        if isinstance(host, Plane):
            if isinstance(direction, list):
                axis = add(mul(host.u, direction[0]), mul(host.v, direction[1]))
                if norm(axis) < 1e-9:
                    raise LibraryError(
                        "pattern_linear.direction",
                        "nonzero in-plane direction",
                        direction,
                        ["u", "v"],
                    )
                axes = (unit(axis),)
            elif direction in ("u", "v"):
                axes = (getattr(host, direction),)
            else:
                raise LibraryError(
                    "pattern_linear.direction",
                    "explicit plane direction",
                    direction,
                    ["u", "v", "[u,v]"],
                )
        elif isinstance(host, CylFace):
            if direction not in (None, "axis"):
                raise LibraryError(
                    "pattern_linear.direction",
                    "axial direction on a cylindrical host",
                    direction,
                    ["axis"],
                )
            axes = (host.dir,)
        else:
            raise LibraryError(
                "pattern_linear.host",
                "plane or cylinder port",
                getattr(host, "kind", None),
            )
    centers = [(n - 1) / 2 if p["anchor"] == "center" else 0 for n in count]
    result = []
    # u index varies first. This stable enumeration is also the explicit [i]
    # reference order; there is no set iteration or geometric sorting.
    for j in range(count[1] if grid else 1):
        for i in range(count[0]):
            offset = mul(axes[0], (i - centers[0]) * spacing[0])
            if grid:
                offset = add(offset, mul(axes[1], (j - centers[1]) * spacing[1]))
            result.append(Isometry(add(seed.origin, offset), seed.x, seed.y, seed.z))
    return tuple(result)
