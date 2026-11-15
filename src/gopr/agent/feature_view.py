"""Present the model with decisions grouped by feature."""

from copy import deepcopy
from functools import lru_cache
from collections import Counter

from .plan import PlanEnvironment, STAGES
from .prompts import compact


def memory(env):
    from .interface import presented
    from .expressions import graph_field_names
    from .parameters import slots
    from .bindings import topology_projection
    from .lower import _binding

    state = env.state
    names, _ = graph_field_names(env) if state.nodes else ({}, {})
    rows = (
        ["DECLARED ORDER " + ",".join(n["id"] for n in state.nodes)]
        if state.nodes
        else []
    )
    quotes = Counter(a["quote"] for f in state.design for a in f["ledger"])
    shared_quotes = {
        q: "Q" + str(i + 1)
        for i, q in enumerate(
            q for q, count in quotes.items() if count > 1 and len(q) >= 16
        )
    }
    reasons = Counter()

    def count_reasons(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if key == "reason" and isinstance(child, str):
                    reasons[child] += 1
                else:
                    count_reasons(child)
        elif isinstance(value, list):
            for child in value:
                count_reasons(child)

    count_reasons([state.values, state.overrides, state.relations])
    shared_reasons = {
        r: "R" + str(i + 1)
        for i, r in enumerate(
            r for r, count in reasons.items() if count > 1 and len(r) >= 48
        )
    }
    if shared_quotes:
        rows.append("EXCERPTS " + compact({v: k for k, v in shared_quotes.items()}))
    if shared_reasons:
        rows.append("REASONS " + compact({v: k for k, v in shared_reasons.items()}))
    shown = set()
    pending = env.prepared().pending if state.stage == "PARAM" else ()
    active = slots(env) if state.stage == "PARAM" else {}

    def label(path):
        return names.get(path, path)

    def atom_refs(value):
        if isinstance(value, dict):
            return {
                (
                    "reason_ref"
                    if k == "reason" and isinstance(v, str) and v in shared_reasons
                    else k
                ): shared_reasons[v]
                if k == "reason" and isinstance(v, str) and v in shared_reasons
                else label(v)
                if k == "ref" and isinstance(v, str)
                else atom_refs(v)
                for k, v in value.items()
            }
        if isinstance(value, list):
            return [atom_refs(v) for v in value]
        return deepcopy(value)

    def numeric_bindings(value, path):
        if _binding(value) or type(value) in (int, float):
            rows.append("    " + label(path) + "=" + compact(atom_refs(value)))
        elif isinstance(value, dict):
            for key, child in value.items():
                numeric_bindings(child, path + "." + key)
        elif isinstance(value, list):
            for i, child in enumerate(value):
                numeric_bindings(child, path + "." + str(i))

    def node_view(node):
        nid = node["id"]
        if nid in shown:
            rows.append("  uses " + nid)
            return
        shown.add(nid)
        flat = presented("RECALL_FINE", {"nodes": [node]})["nodes"][0]
        options = {k: v for k, v in flat.items() if k not in ("id", "op", "implements")}
        relation = state.relations.get(nid)
        rows.append(
            "  "
            + nid
            + " "
            + node["op"]
            + "/"
            + env.cards.library.ops[node["op"]].effect
            + (
                " implements=" + ",".join(node["implements"])
                if len(node["implements"]) > 1
                else ""
            )
            + (" " + compact(options) if options else "")
            + (
                " relations=?"
                if relation is None and state.stage in ("RELATION", "PARAM", "BUILD")
                else ""
            )
        )
        if relation is not None:
            if not relation["relations"]:
                rows.append("    base")
            for item in relation["relations"]:
                for name, fields in item.items():
                    rows.append(
                        "    " + name + " " + compact(topology_projection(name, fields))
                    )
            for i, item in enumerate(relation["relations"]):
                numeric_bindings(item, nid + ".relations." + str(i))
        for channel, values in (("value", state.values), ("override", state.overrides)):
            for path, atom in values.items():
                if path.split(".", 1)[0] == nid:
                    rows.append(
                        "    "
                        + label(path)
                        + "="
                        + compact(atom_refs(atom))
                        + " ["
                        + channel
                        + "]"
                    )
        for name, (path, _) in active.items():
            if name.split(".", 1)[0] == nid and path in pending:
                rows.append("    " + name + "=?")

    for feature in state.design:
        fid = feature["id"]
        rows.append(fid + " " + feature["term"] + " | " + feature["shape"])
        for item in feature["ledger"]:
            rows.append(
                "  "
                + fid
                + "."
                + item["id"]
                + " "
                + str(item["kind"])
                + " "
                + (
                    "value=quote"
                    if item["value"] == item["quote"]
                    else compact(item["value"])
                )
                + (" " + str(item["unit"]) if item.get("unit") is not None else "")
                + " quote="
                + (
                    shared_quotes[item["quote"]]
                    if item["quote"] in shared_quotes
                    else compact(item["quote"])
                )
            )
        if fid in state.coarse:
            choice = state.coarse[fid]
            rows.append(
                "  candidates="
                + compact(
                    choice["candidates"] if set(choice) == {"candidates"} else choice
                )
            )
        for item in state.unsupported:
            if item["feature"] == fid:
                rows.append("  UNSUPPORTED " + compact(item))
        for node in state.nodes:
            if fid in node["implements"]:
                node_view(node)
    # Preserve every declared node even in diagnostic states without its owner.
    for node in state.nodes:
        if node["id"] not in shown:
            rows.append("UNASSOCIATED NODE")
            node_view(node)
    return "\n".join(rows) or "(empty graph)"


@lru_cache(maxsize=5)
def examples(stage):
    from .examples import parts, interaction_writes
    from .examples import _example_cards
    from .interface import canonical
    from .bindings import write_canonical
    from .parameters import examples as numeric_examples

    cards = _example_cards()
    rows = []
    numeric = (
        {row["example"]: row["write"] for row in numeric_examples()}
        if stage == "PARAM"
        else {}
    )
    for part in parts():
        env = PlanEnvironment(part["prompt"], cards)
        writes = interaction_writes(part, cards)
        for previous in STAGES[: STAGES.index(stage)]:
            write_canonical(
                env, canonical(previous, writes[previous], cards, env.state)
            )
            env.advance()
        rows.append(
            {
                "example": part["id"],
                "synthetic_requirement": part["prompt"],
                "previous_graph": memory(env),
                "write": deepcopy(numeric.get(part["id"], writes[stage])),
            }
        )
    return rows


def components(env, rendered):
    result = deepcopy(rendered)
    graph = memory(env)
    if "\nDEGRADED " in result["graph"]:
        graph += "\nDEGRADED " + result["graph"].split("\nDEGRADED ", 1)[1]
    result.update(
        graph=graph,
        examples="\n".join(
            "EXAMPLE "
            + r["example"]
            + "\nREQUIREMENT "
            + r["synthetic_requirement"]
            + "\nPREVIOUS GRAPH\n"
            + r["previous_graph"]
            + "\nWRITE "
            + compact(r["write"])
            for r in examples(env.state.stage)
        ),
    )
    return result
