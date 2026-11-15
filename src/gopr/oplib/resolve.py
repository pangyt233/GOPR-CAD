"""Resolved instance geometry and dependency traversal, without a second Graph."""

from dataclasses import dataclass
from .errors import LibraryError


@dataclass(frozen=True)
class ResolvedInstance:
    frame: object
    parameters: dict
    # Analytic ports are local to this instance; each may have different
    # host-derived dimensions. They are transformed only on reference binding.
    ports: dict
    # Explicit current host instance selected while resolving placement. Keep
    # its identity, not a stale native face snapshot, for execution admission.
    host_reference: str | None = None
    # on_edge has two ordered physical supports; both must survive and touch.
    support_references: tuple = ()
    target_reference: str | None = None
    depth_bounds: tuple | None = None


@dataclass(frozen=True)
class ResolvedFeature:
    id: str
    op: str
    instances: tuple


def resolve(graph, resolve_feature):
    """Evaluate in graph order using an explicitly supplied deterministic rule.

    This is a core orchestration seam, not an implementation of M4 relations.
    Each callback sees only previously resolved dependencies.
    """
    states = {}
    for name in graph.order:
        feature = graph.features[name]
        inputs = {dep: states[dep] for dep in feature.dependencies}
        value = resolve_feature(feature, inputs)
        if (
            not isinstance(value, ResolvedFeature)
            or value.id != name
            or value.op != feature.op
        ):
            raise LibraryError(
                "resolve." + name,
                "ResolvedFeature for the same feature and operation",
                type(value).__name__,
            )
        if not value.instances:
            raise LibraryError(
                "resolve." + name + ".instances", "one or more resolved instances", []
            )
        if any(
            not isinstance(instance, ResolvedInstance) for instance in value.instances
        ):
            raise LibraryError(
                "resolve." + name + ".instances",
                "resolved per-instance frame, parameters and ports",
                value.instances,
            )
        states[name] = value
    return states
