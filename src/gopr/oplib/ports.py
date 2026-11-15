"""Bind declared references to resolved instances and surviving physical faces.

This is a read-only view of execution results and the current tracked B-rep.
It never substitutes an ancestor, another instance or an analytic look-alike.
"""

from dataclasses import dataclass
from .errors import LibraryError
from .graph import Reference


@dataclass(frozen=True)
class BoundPort:
    reference: Reference
    geometry: object
    role: str
    frame: object
    faces: tuple = ()

    @property
    def name(self):
        r = self.reference
        return f"{r.node}[{r.instance}].{r.port}"


class PortContext:
    def __init__(self, library, states, current=None):
        self.library, self.states, self.current = library, states, current

    def _bind(self, ref, path, types, roles):
        feature = self.states[ref.node]
        instance = feature.instances[ref.instance]
        definition = self.library.ops[feature.op].port(ref.port, path)
        if ref.port not in instance.ports:
            raise LibraryError(
                path, "port present in this resolved variant", ref.port, instance.ports
            )
        geometry = instance.ports[ref.port]
        kind = getattr(geometry, "kind", None)
        declared = definition["type"]
        declared = (declared,) if isinstance(declared, str) else declared
        if kind not in declared:
            raise LibraryError(
                path,
                "resolved geometry agrees with its declared port type",
                kind,
                declared,
            )
        if types and kind not in types:
            raise LibraryError(path, "compatible actual port type", kind, types)
        role = definition["role"]
        if roles and role not in roles:
            raise LibraryError(path, "compatible port evidence role", role, roles)
        faces = []
        if role == "surface":
            if self.current is None:
                raise LibraryError(
                    path, "current B-rep evidence for physical face admission", None
                )
            for record in self.current.faces:
                if any(
                    s.feature == ref.node
                    and s.instance == ref.instance
                    and s.port == ref.port
                    for s in record.sources
                ):
                    if not any(record.face.wrapped.IsSame(f.wrapped) for f in faces):
                        faces.append(record.face)
            if not faces:
                raise LibraryError(
                    path,
                    "surviving physical port in current part",
                    f"{ref.node}[{ref.instance}].{ref.port}",
                )
        return BoundPort(
            ref, geometry.moved(instance.frame), role, instance.frame, tuple(faces)
        )

    def available(self, *, types=(), roles=()):
        result = []
        for name, feature in self.states.items():
            for i, instance in enumerate(feature.instances):
                for port in instance.ports:
                    try:
                        bound = self._bind(
                            Reference(name, port, i), "ports", types, roles
                        )
                    except LibraryError:
                        continue
                    result.append(bound.name)
        return tuple(sorted(result))

    def bind(self, text, *, types=(), roles=(), path="reference"):
        ref = Reference.parse(text, path)
        options = self.available(types=types, roles=roles)
        if ref.node not in self.states:
            raise LibraryError(path, "already resolved feature", ref.node, options)
        instances = self.states[ref.node].instances
        indices = range(len(instances)) if ref.instance is None else (ref.instance,)
        if not instances or (
            ref.instance is not None and ref.instance >= len(instances)
        ):
            raise LibraryError(
                path, "existing resolved instance index", ref.instance, options
            )
        result = []
        for i in indices:
            try:
                result.append(
                    self._bind(Reference(ref.node, ref.port, i), path, types, roles)
                )
            except LibraryError as error:
                raise LibraryError(
                    error.path, error.expected, error.actual, options
                ) from None
        return tuple(result)

    def one(self, text, *, types=(), roles=(), path="reference"):
        result = self.bind(text, types=types, roles=roles, path=path)
        if len(result) != 1:
            raise LibraryError(
                path,
                "one explicit instance for this constraint",
                text,
                [p.name for p in result],
            )
        return result[0]
