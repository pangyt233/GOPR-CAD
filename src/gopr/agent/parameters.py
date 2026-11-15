"""Convert explicit numbers and expressions into typed parameter bindings."""

from copy import deepcopy
from functools import lru_cache
import json
from gopr.oplib.errors import LibraryError
from .plan import PlanEnvironment, STAGES
from .interface import canonical as stage_payload
from .expressions import graph_field_names, parameters_payload
from .bindings import numeric_schema, write_canonical

INSTRUCTION = """Write values:{"Node.slot":number or "arithmetic formula"}, optionally why:"choice reason".
Use only the displayed numeric slots. Units follow the slot contract; counts have no unit.
Formula operators: + - * / and Node.slot references. Choose values and calculations yourself.
Omit inherited fields and fields that do not belong to this selected structure.
On rejection resubmit this stage's complete values object, removing the indicated bad item.
No hidden draft is merged into your retry. Do not change operators, hosts or structural options here."""


def environment(cards, state):
    env = PlanEnvironment(state.prompt, cards)
    env.state = deepcopy(state)
    return env


def slots(env):
    forward, inverse = graph_field_names(env)
    prepared = env.prepared()
    result = {}
    for path, name in sorted(forward.items(), key=lambda row: row[1]):
        schema = numeric_schema(path, env.state, env.cards)
        locked = prepared.readonly.get(path, {})
        if (
            schema.get("type") not in ("number", "integer")
            or locked.get("owner") == "RELATION"
            or locked.get("source") == "derived"
        ):
            continue
        result[name] = (path, schema)
    return result


def convert(payload, env):
    from .tool_json import form_payload

    p = form_payload("PARAM", payload)
    if not isinstance(p, dict) or set(p) - {"values", "override_defaults", "why"}:
        raise LibraryError(
            "PARAM",
            "values object and optional why; remove other top-level items",
            p,
            ["delete the unlisted item"],
        )
    forward, inverse = graph_field_names(env)
    inverse.update({path: path for path in forward})
    atoms, plain, seen = {"values": {}, "override_defaults": {}}, {}, set()
    why = p.get("why", "Explicit parameter decision.")
    if not isinstance(why, str) or not why.strip():
        raise LibraryError(
            "PARAM.why", "nonempty reason or omit why", why, ["delete why"]
        )
    for channel in ("values", "override_defaults"):
        values = p.get(channel, {})
        if not isinstance(values, dict):
            raise LibraryError(
                "PARAM." + channel,
                "object keyed by displayed numeric slot",
                values,
                ["replace with an object"],
            )
        for name, value in values.items():
            path = inverse.get(name, name)
            if path in seen:
                raise LibraryError(
                    name,
                    "one channel and spelling per slot",
                    value,
                    ["delete the duplicate item"],
                )
            seen.add(path)
            if isinstance(value, dict):
                atoms[channel][path] = deepcopy(value)
            else:
                plain[forward.get(path, name)] = value
    # Old fully typed submissions preserve their exact canonical provenance.
    result = stage_payload("PARAM", atoms, env.cards, env.state)
    if not plain:
        return result, {}
    current = environment(env.cards, env.state)
    current.state.values.update(deepcopy(result["values"]))
    current.state.overrides.update(deepcopy(result["override_defaults"]))
    grouped = {}
    active = slots(env)
    for name, value in plain.items():
        if name not in active:
            raise LibraryError(
                name,
                "displayed writable numeric slot; delete this item",
                value,
                ["delete " + name, "writable: " + ", ".join(active)],
            )
        nid, key = name.split(".", 1)
        grouped.setdefault(nid, {"why": why})[key] = value
    # The same registered name map is used for keys and formula references.
    guides = {}
    for feature in env.state.design:
        numbers = []
        for item in feature["ledger"]:
            values = (
                item["value"] if item["kind"] == "range" else {"value": item["value"]}
            )
            for suffix, value in values.items():
                if type(value) in (int, float):
                    numbers.append(
                        {
                            "value": value,
                            "unit": item.get("unit"),
                            "quote": item["quote"],
                            "ref": feature["id"]
                            + "."
                            + item["id"]
                            + ("." + suffix if item["kind"] == "range" else ""),
                        }
                    )
        guides[feature["id"]] = {"numbers": numbers}
    mapped, sources = parameters_payload(
        grouped, current, guides, field_map=(forward, inverse)
    )
    for channel in result:
        result[channel].update(mapped[channel])
    return result, sources


def recover_parameters(payload, env):
    """Delete located invalid entries, then evaluate remaining explicit formulas together.

    Called only after the repair budget, never during an ordinary model retry.
    No value, expression, topology, or missing argument is filled or changed.
    """
    from .tool_json import form_payload

    p = form_payload("PARAM", payload)
    _, inverse = graph_field_names(env)
    discarded = []
    for _ in range(
        1
        + sum(
            len(p.get(c, {}))
            for c in ("values", "override_defaults")
            if isinstance(p.get(c), dict)
        )
    ):
        try:
            return convert(p, env)[0], discarded
        except LibraryError as error:
            path = str(error.path)
            matches = []
            for channel in ("values", "override_defaults"):
                for name in (
                    p.get(channel, {}) if isinstance(p.get(channel), dict) else ()
                ):
                    native = inverse.get(name, name)
                    if any(
                        path == key or path.startswith(key + ".")
                        for key in (name, native)
                    ):
                        matches.append((channel, name, native))
            if not matches:
                raise
            for channel, name, native in matches:
                del p[channel][name]
                discarded.append(native)
    raise AssertionError("Each numeric recovery pass must remove a located item")


def canonical(stage, payload, cards, state=None):
    if stage != "PARAM":
        return stage_payload(stage, payload, cards, state)
    return convert(payload, environment(cards, state))[0]


def tools(env):
    if env.state.stage != "PARAM":
        from .prompts import tools as original

        return original(env.state.stage, env)
    props = {}
    for name, (_, schema) in slots(env).items():
        literal = {"type": schema["type"]}
        for src, dst in (
            ("min", "minimum"),
            ("max", "maximum"),
            ("exclusive_min", "exclusiveMinimum"),
            ("exclusive_max", "exclusiveMaximum"),
        ):
            if src in schema:
                literal[dst] = schema[src]
        props[name] = {"anyOf": [literal, {"type": "string"}]}
    return [
        {
            "type": "function",
            "function": {
                "name": "write",
                "description": "Submit the complete current PARAM values; no structural decisions.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "values": {
                            "type": "object",
                            "properties": props,
                            "additionalProperties": False,
                        },
                        "why": {"type": "string"},
                    },
                    "required": ["values"],
                    "additionalProperties": False,
                },
            },
        }
    ]


def memory(env):
    from .prompts import compact
    from .interface import presented

    rows = []
    for feature in env.state.design:
        rows.append(feature["id"] + " " + feature["term"] + " " + feature["shape"])
        for item in feature["ledger"]:
            rows.append(
                "  "
                + feature["id"]
                + "."
                + item["id"]
                + " "
                + compact(item["value"])
                + " quote="
                + compact(item["quote"])
            )
    for node in env.state.nodes:
        row = presented("RECALL_FINE", {"nodes": [node]})["nodes"][0]
        rows.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
    rows.append(
        "TOPOLOGY " + compact(presented("RELATION", {"nodes": env.state.relations}))
    )
    return "\n".join(rows)


@lru_cache(maxsize=1)
def examples():
    from .examples import parts, interaction_writes
    from .examples import _example_cards

    cards = _example_cards()
    rows = []
    for part in parts():
        env = PlanEnvironment(part["prompt"], cards)
        writes = interaction_writes(part, cards)
        for stage in STAGES[: STAGES.index("PARAM")]:
            write_canonical(env, stage_payload(stage, writes[stage], cards, env.state))
            env.advance()
        previous = memory(env)
        typed = stage_payload("PARAM", writes["PARAM"], cards, env.state)
        selected = environment(cards, env.state)
        write_canonical(selected, typed)
        prepared = selected.prepared()
        forward, inverse = graph_field_names(env)
        values = {}
        for channel in ("values", "override_defaults"):
            for path, atom in typed.get(channel, {}).items():
                # Show the source example's selected value; do not infer any new value.
                values[forward[path]] = prepared.provenance[path]["value"]
        rows.append(
            {
                "example": part["id"],
                "synthetic_requirement": part["prompt"],
                "previous_graph": previous,
                "write": {
                    "values": values,
                    "why": " ".join(
                        dict.fromkeys(
                            a["reason"]
                            for c in typed.values()
                            for a in c.values()
                            if isinstance(a, dict) and a.get("reason")
                        )
                    )
                    or "Explicit example dimensions.",
                },
            }
        )
    return rows


def components(env, repairs=(), rendered=None):
    from .prompts import components as original, compact
    from .operation_usage import numeric_meaning
    from .interface import signature

    result = deepcopy(rendered) if rendered is not None else original(env, repairs)
    if env.state.stage != "PARAM":
        return result
    prepared = env.prepared()
    active = slots(env)
    required = [
        name + "=" + signature(schema)
        for name, (path, schema) in active.items()
        if path in prepared.pending
    ]
    optional = [
        name for name, (path, _) in active.items() if path not in prepared.pending
    ]
    result.update(
        stage="STAGE PARAM\n" + INSTRUCTION,
        cards="\n".join(
            numeric_meaning(op, env.cards)
            for op in sorted({n["op"] for n in env.state.nodes})
        )
        + "\nREQUIRED "
        + ", ".join(required)
        + "\nOPTIONAL "
        + ", ".join(optional),
        graph=memory(env)
        + (
            "\nDEGRADED " + result["graph"].split("\nDEGRADED ", 1)[1]
            if "\nDEGRADED " in result["graph"]
            else ""
        ),
        todo="Complete required numeric slots. Inherited sizes are already handled; do not submit them.",
        examples="\n".join(
            "EXAMPLE "
            + r["example"]
            + "\nREQUIREMENT "
            + r["synthetic_requirement"]
            + "\nPREVIOUS GRAPH\n"
            + r["previous_graph"]
            + "\nWRITE "
            + compact(r["write"])
            for r in examples()
        ),
    )
    return result


def compact_overflow(env, rendered):
    """Losslessly share repeated PARAM reasons in a rolled-back graph view.

    Called by the controller ONLY after the original template exceeds budget.
    No canonical state, public requirement, example, or engineering choice is
    removed. PARAM uses a different renderer and is deliberately not rewritten.
    """
    from collections import Counter
    from hashlib import sha256
    from .prompts import graph_memory, compact

    if env.state.stage == "PARAM" or not isinstance(rendered, dict):
        return None
    original = env.memory()
    visible = rendered.get("graph", "")
    if visible != original and not visible.startswith(original + "\n"):
        return None
    reasons = Counter()
    collision = False

    def collect(value):
        nonlocal collision
        if isinstance(value, dict):
            collision |= "reason_ref" in value
            for key, child in value.items():
                if key == "reason" and isinstance(child, str):
                    reasons[child] += 1
                else:
                    collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)

    collect(env.state.values)
    repeated = [reason for reason, count in reasons.items() if count > 1]
    if not repeated or collision:
        return None
    names = {reason: "R" + str(i + 1) for i, reason in enumerate(repeated)}
    table = {name: reason for reason, name in names.items()}

    def replace(value):
        if isinstance(value, dict):
            return {
                (
                    "reason_ref"
                    if key == "reason" and isinstance(child, str) and child in names
                    else key
                ): (
                    names[child]
                    if key == "reason" and isinstance(child, str) and child in names
                    else replace(child)
                )
                for key, child in value.items()
            }
        if isinstance(value, list):
            return [replace(child) for child in value]
        return deepcopy(value)

    display = deepcopy(env.state)
    display.values = replace(display.values)
    graph = (
        graph_memory(display)
        + "\nSHARED_REASONS "
        + compact(table)
        + "\nEND_SHARED_REASONS"
        + visible[len(original) :]
    )
    result = deepcopy(rendered)
    result["graph"] = graph
    return result, {
        "kind": "equal-reason-references",
        "reason_count": len(table),
        "interned_occurrences": sum(reasons[r] for r in repeated),
        "original_graph_sha256": sha256(visible.encode()).hexdigest(),
        "rendered_graph_sha256": sha256(graph.encode()).hexdigest(),
    }


def feedback(error, env):
    from .prompts import compact

    forward, _ = graph_field_names(env)
    path = str(getattr(error, "path", "PARAM"))
    for native, short in sorted(forward.items(), key=lambda row: -len(row[0])):
        if path == native or path.startswith(native + "."):
            path = short + path[len(native) :]
            break
    names = list(slots(env))
    return (
        path
        + ": "
        + str(getattr(error, "expected", error))
        + "; submitted "
        + compact(getattr(error, "actual", None))[:320]
        + "\nAllowed: resubmit values using only "
        + compact(names)
        + ". Delete an unlisted item; an unsatisfied required slot still needs your value."
        + "\nRetain your own numeric decisions; use a finite number or arithmetic formula. This rejected object is not merged into a later retry."
    )
