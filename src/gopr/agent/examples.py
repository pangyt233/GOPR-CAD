"""Stage examples rendered from the public, build-checked source parts."""

from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from gopr.oplib.spec import load_data
from .cards import Cards
from .plan import PlanEnvironment, STAGES


@lru_cache(maxsize=1)
def all_parts():
    return load_data(Path(__file__).with_name("public") / "example_parts.yaml")["parts"]


def parts():
    return [p for p in all_parts() if "canonical" in p and "graph" in p]


def interaction_writes(part, cards=None):
    """Render the source chain through the agent interface, preserving its final graph."""
    from .interface import canonical, presented
    from .bindings import write_canonical
    from .lower import _binding

    cards = cards or Cards()
    env = PlanEnvironment(part["prompt"], cards)
    writes = {}
    deferred = {}

    def atoms(value, path):
        if _binding(value) and "field" not in value:
            deferred[path] = deepcopy(value)
            return
        if isinstance(value, dict):
            for k, v in value.items():
                atoms(v, path + "." + k)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                atoms(v, path + "." + str(i))

    for stage in STAGES[:-1]:
        payload = deepcopy(part["canonical"][stage])
        if stage == "RELATION":
            for node, row in payload["nodes"].items():
                for i, rel in enumerate(row["relations"]):
                    atoms(rel, node + ".relations." + str(i))
        if stage == "PARAM":
            payload.setdefault("values", {}).update(deferred)
        writes[stage] = presented(stage, payload, env)
        write_canonical(env, canonical(stage, writes[stage], cards, env.state))
        env.advance()
    assert env.compile()[0].data() == part["graph"], (
        part["id"] + " actor projection changed native graph"
    )
    return writes


@lru_cache(maxsize=30)
def _render(stage, count):
    cards = Cards()
    rows = []
    for p in parts()[:count]:
        writes = interaction_writes(p, cards)
        env = PlanEnvironment(p["prompt"], cards)
        for previous in STAGES[: STAGES.index(stage)]:
            from .interface import canonical
            from .bindings import write_canonical

            write_canonical(
                env, canonical(previous, writes[previous], cards, env.state)
            )
            env.advance()
        write = deepcopy(writes[stage])
        graph = env.memory()
        rows.append(
            {
                "example": p["id"],
                "synthetic_requirement": p["prompt"],
                "previous_graph": graph,
                "write": write,
            }
        )
    return rows


def render(stage, count=5):
    assert stage in STAGES[:-1] and 0 <= count <= 5
    return deepcopy(_render(stage, count))


@lru_cache(maxsize=1)
def _example_cards():
    from .cards import Cards

    return Cards()  # Immutable public specs; never share per-case State.
