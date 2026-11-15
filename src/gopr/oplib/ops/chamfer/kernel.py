"""Explicit measurement-face chamfer; no implicit choice for unequal setbacks."""

import math
from ...errors import LibraryError
from .._common import parameters, cad_boundary


def validate(p):
    return parameters("chamfer", p)


def ports(p):
    validate(p)
    return {}


@cad_boundary("chamfer")
def algorithm(part, edges, p):
    p = validate(p)
    edges = tuple(edges)
    if not edges:
        raise LibraryError(
            "chamfer.edges", "at least one existing edge", [], ["edges selector"]
        )
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeChamfer

    builder = BRepFilletAPI_MakeChamfer(part.wrapped)
    available = part.Edges()
    faces = part.Faces()
    for i, selection in enumerate(edges):
        if isinstance(selection, (tuple, list)) and len(selection) == 2:
            edge, face = selection
        else:
            edge, face = selection, None
        path = f"chamfer.edges[{i}]"
        if not any(edge.isSame(candidate) for candidate in available):
            raise LibraryError(
                path,
                "edge belonging to current part",
                "foreign edge",
                ["edges selector"],
            )
        if face is None:
            if p["angle"] != 45:
                raise LibraryError(
                    path + ".face",
                    "explicit measurement face for c+angle",
                    None,
                    ["edge/reference-face pair"],
                )
            builder.Add(p["c"], edge.wrapped)
        else:
            if not any(face.isSame(f) for f in faces) or not any(
                edge.isSame(e) for e in face.Edges()
            ):
                raise LibraryError(
                    path + ".face",
                    "current face adjacent to selected edge",
                    "nonadjacent or foreign face",
                    ["adjacent reference face"],
                )
            builder.AddDA(p["c"], math.radians(p["angle"]), edge.wrapped, face.wrapped)
    # A full plane/cone circular rim has an exact equal-setback construction.
    # Keep the declared selection intact; partial or general edges use OCC.
    from .circular_rim import algorithm as circular_rim

    exact = circular_rim(part, edges, p)
    return builder if exact is None else exact


@cad_boundary("chamfer")
def apply(part, edges, p):
    builder = algorithm(part, edges, p)
    builder.Build()
    if not builder.IsDone():
        raise LibraryError(
            "chamfer.params",
            "bevel feasible for selected edges",
            p,
            ["smaller c", "different angle or edges"],
        )
    import cadquery as cq

    result = cq.Shape.cast(builder.Shape())
    if not result.isValid() or len(result.Solids()) != 1:
        raise LibraryError(
            "chamfer.result",
            "one valid solid after chamfer",
            {"valid": result.isValid(), "solids": len(result.Solids())},
        )
    return result
