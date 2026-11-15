"""Constant-radius edge fillet; native history remains available to the builder."""

from ...errors import LibraryError
from .._common import parameters, cad_boundary


def validate(p):
    return parameters("fillet", p)


def ports(p):
    validate(p)
    return {}


@cad_boundary("fillet")
def algorithm(part, edges, p):
    p = validate(p)
    edges = tuple(edges)
    if not edges:
        raise LibraryError(
            "fillet.edges", "at least one existing edge", [], ["edges selector"]
        )
    available = part.Edges()
    for i, edge in enumerate(edges):
        if not any(edge.isSame(candidate) for candidate in available):
            raise LibraryError(
                f"fillet.edges[{i}]",
                "edge belonging to the current part",
                "foreign edge",
                ["edges selector"],
            )
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet

    builder = BRepFilletAPI_MakeFillet(part.wrapped)
    for edge in edges:
        builder.Add(p["r"], edge.wrapped)
    return builder


@cad_boundary("fillet")
def apply(part, edges, p):
    builder = algorithm(part, edges, p)
    builder.Build()
    if not builder.IsDone():
        raise LibraryError(
            "fillet.params.r",
            "radius feasible for the selected edges",
            p["r"],
            ["smaller radius", "different edges"],
        )
    import cadquery as cq

    result = cq.Shape.cast(builder.Shape())
    if not result.isValid() or len(result.Solids()) != 1:
        raise LibraryError(
            "fillet.result",
            "one valid solid after fillet",
            {"valid": result.isValid(), "solids": len(result.Solids())},
        )
    return result
