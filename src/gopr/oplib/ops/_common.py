"""Small shared kernel boundary; no legacy registry or implicit geometry choices."""

from functools import lru_cache, wraps
from pathlib import Path
from dataclasses import dataclass
from ..errors import LibraryError
from ..spec import OpSpec, load_data, validate_parameters


@lru_cache(None)
def spec(name):
    path = Path(__file__).parent / name / "spec.yaml"
    return OpSpec.parse(load_data(path), str(path))


def parameters(name, raw):
    definition = spec(name)
    # Kernels consume resolved values; public graph inputs still use params only.
    return validate_parameters(
        raw, {**definition.params, **definition.derived}, name + ".params"
    )


def cad_boundary(name):
    def decorate(fn):
        @wraps(fn)
        def run(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except LibraryError:
                raise
            except Exception as exc:
                raise LibraryError(
                    name + "." + fn.__name__,
                    "completed kernel operation",
                    type(exc).__name__,
                ) from None

        return run

    return decorate


@dataclass(frozen=True)
class InternalFace:
    """A constructor role for provenance only; never a public port name."""

    role: str


def _profile(edges):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeFace

    wire = BRepBuilderAPI_MakeWire()
    assembled = {}
    for name, edge in edges.items():
        wire.Add(edge.wrapped)
        assembled[name] = wire.Edge()
    profile = BRepBuilderAPI_MakeFace(wire.Wire(), True).Face()
    return profile, assembled


def profile_prism(edges, height, *, direction=(0, 0, 1), cap_ports=("bottom", "top")):
    """Extrude ordered, named edges; retain their actual assembly identities."""
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Vec

    profile, assembled = _profile(edges)
    maker = BRepPrimAPI_MakePrism(
        profile, gp_Vec(*(height * d for d in direction)), True, True
    )
    faces = {
        cap_ports[0]: (cq.Face(maker.FirstShape()),),
        cap_ports[1]: (cq.Face(maker.LastShape()),),
    }
    faces.update(
        {
            name: tuple(cq.Face(face) for face in maker.Generated(edge))
            for name, edge in assembled.items()
        }
    )
    return cq.Shape.cast(maker.Shape()), faces


def profile_revolve(edges):
    """Revolve the explicit radial/XZ profile around +Z, preserving edge roles."""
    import math
    import cadquery as cq
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCP.gp import gp_Ax1, gp_Pnt, gp_Dir
    from OCP.TopAbs import TopAbs_FACE

    profile, assembled = _profile(edges)
    maker = BRepPrimAPI_MakeRevol(
        profile, gp_Ax1(gp_Pnt(), gp_Dir(0, 0, 1)), 2 * math.pi, True
    )
    faces = {
        name: tuple(
            cq.Face(face)
            for face in maker.Generated(edge)
            if face.ShapeType() == TopAbs_FACE
        )
        for name, edge in assembled.items()
    }
    return cq.Shape.cast(maker.Shape()), faces


def inherited_ports(shape, algorithm, *inputs):
    """Follow exact native face history inside a compound kernel construction.

    Temporary construction faces need not be public ports. Final completeness
    is checked by build.seed; this helper never invents a label for a new face.
    """
    actual = shape.Faces()
    out = {}
    for mapping in inputs:
        for name, faces in mapping.items():
            for face in faces:
                targets = [
                    face.wrapped,
                    *algorithm.Modified(face.wrapped),
                    *algorithm.Generated(face.wrapped),
                ]
                for target in targets:
                    for result in actual:
                        if result.wrapped.IsSame(target):
                            entries = out.setdefault(name, [])
                            if not any(result.isSame(prior) for prior in entries):
                                entries.append(result)
    return {name: tuple(faces) for name, faces in out.items()}
