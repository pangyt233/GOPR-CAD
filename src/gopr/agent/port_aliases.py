"""Explicit short names for declared public ports; never select a missing host."""

from copy import deepcopy


def entries(state, cards):
    result = []
    i = 0
    for node in state.nodes:
        for name, spec in cards.library.ops[node["op"]].ports.items():
            alias = None
            if "<i>" not in name:
                i += 1
                alias = "p" + str(i)
            types = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
            result.append(
                {
                    "node": node["id"],
                    "alias": alias,
                    "reference": node["id"] + "." + name,
                    "type": "/".join(types),
                    "role": spec["role"],
                    "when": spec.get("when")
                    or cards.metadata["ops"][node["op"]]
                    .get("port_conditions", {})
                    .get(name),
                }
            )
    return result


def table(state, cards, only=None):
    rows = {}
    for e in entries(state, cards):
        if only is not None and e["alias"] not in only:
            continue
        label = e["reference"] + ":" + e["type"] + "/" + e["role"]
        if e["when"]:
            label += " [when " + e["when"] + "]"
        rows.setdefault(e["node"], []).append(label)
    return "\n".join(
        node + " ports | " + "; ".join(values) for node, values in rows.items()
    )


def _map(value, schema, mapping):
    if schema.get("type") == "reference" and isinstance(value, str):
        return mapping.get(value, value)
    if "one_of" in schema:
        for b in schema["one_of"]:
            kind = b.get("type")
            if (
                kind == "reference"
                and isinstance(value, str)
                or kind == "array"
                and isinstance(value, list)
                or kind == "object"
                and isinstance(value, dict)
                and value
                and set(value) <= set(b.get("properties", {}))
            ):
                return _map(value, b, mapping)
        return deepcopy(value)
    if schema.get("type") == "object" and isinstance(value, dict):
        return {
            k: _map(v, schema.get("properties", {}).get(k, {}), mapping)
            for k, v in value.items()
        }
    if schema.get("type") == "array" and isinstance(value, list):
        return [_map(v, schema["items"], mapping) for v in value]
    return deepcopy(value)


def transform(payload, state, cards, *, short=False):
    if state is None:
        return deepcopy(payload)
    mapping = {e["alias"]: e["reference"] for e in entries(state, cards) if e["alias"]}
    if short:
        mapping = {v: k for k, v in mapping.items()}
    p = deepcopy(payload)
    nodes = p.get("nodes", {})
    if not isinstance(nodes, dict):
        return p
    for node, row in nodes.items():
        if not isinstance(row, dict) or not isinstance(row.get("relations"), list):
            continue
        for item in row.get("relations", []):
            if not isinstance(item, dict):
                continue
            for relation, value in item.items():
                if relation in cards.library.relations:
                    schema = {
                        "type": "object",
                        "properties": cards.library.relations[relation].params,
                    }
                    item[relation] = _map(value, schema, mapping)
    return p


def used(value):
    if isinstance(value, str):
        return {value}
    if isinstance(value, dict):
        return set().union(*(used(v) for v in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(used(v) for v in value)) if value else set()
    return set()
