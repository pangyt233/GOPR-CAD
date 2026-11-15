"""Compact current-stage observations; public examples share one canonical source."""

import json
from .messages import tools as old_tools


def compact(v):
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def tools(stage, env=None):
    spec = next(t for t in old_tools(stage) if t["function"]["name"] == "write")
    if stage == "DESIGN":
        spec["function"]["parameters"] = {
            "type": "object",
            "properties": {
                "features": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "term": {"type": "string"},
                            "shape": {"type": "string"},
                            "ledger": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "id": {"type": "string"},
                                        "quote": {"type": "string"},
                                        "kind": {
                                            "enum": [
                                                "dimension",
                                                "range",
                                                "count",
                                                "standard",
                                                "relation",
                                                "functional",
                                                None,
                                            ]
                                        },
                                        "value": {},
                                        "unit": {"type": ["string", "null"]},
                                    },
                                    "required": ["id", "quote", "kind", "value"],
                                },
                            },
                        },
                        "required": ["id", "term", "shape", "ledger"],
                    },
                }
            },
            "required": ["features"],
        }
    elif stage == "RECALL_COARSE":
        props = {
            f["id"]: {"type": "array", "items": {"type": "string"}}
            for f in (env.state.design if env else [])
        }
        props["unsupported"] = {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "feature": {"type": "string"},
                    "reason": {"type": "string"},
                },
                "required": ["feature", "reason"],
            },
        }
        spec["function"]["parameters"] = {"type": "object", "properties": props}
    elif stage == "RELATION" and env:
        from .bindings import relation_schema

        spec["function"]["parameters"] = relation_schema(env)
    elif stage == "RECALL_FINE" and env:
        from .interface import fine_node_schema

        spec["function"]["parameters"] = {
            "type": "object",
            "properties": {
                "nodes": {"type": "array", "items": fine_node_schema(env)},
                "unsupported": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "feature": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["feature", "reason"],
                    },
                },
            },
            "required": ["nodes"],
            "additionalProperties": False,
        }
    return [spec]


INSTRUCTIONS = {
    "DESIGN": """Write features:[{id,term,shape,ledger:[{id,quote,kind,value,unit?}]}].
Separate physical features for bodies, cuts and edge treatments; group repeated copies of the same feature. Do not hide a cut inside its host body's description.
One feature may need several ops, but do not select ops in this stage.
kind dimension:number; range:{min,max}; count:integer; standard:string; relation/functional:text or expression; null:null for qualitative.
Exact contiguous original quotes only. Record relative requirements without solving; omit unstated attachments.""",
    "RECALL_COARSE": 'Write each feature id directly as a key with 1 to 3 registered op IDs: {F1:["block"],F2:["hole"]}. No choices wrapper. Unsupported features go in unsupported:[{feature,reason}]. Cover every feature.',
    "RECALL_FINE": "Write nodes:[{id,op,implements:[feature_id],...the selected op's listed options}],unsupported:[{feature,reason}]. No variant wrapper. Cover every feature id using candidates or their direct neighbors. An op with options:none needs only id/op/implements. All numbers belong to PARAM; shape descriptions are already in the ledger, not new op fields.",
    "RELATION": "Write edges:[{node,relation,...topology card fields}]. One base edge, include every issued node. Full ports such as N1.side only. Select host/reference faces, line/grid/polar pattern and through/up_to. Do not submit numbers or ledger bindings here; coordinates, station distances, angles, counts and sizes belong in PARAM.",
    "PARAM": 'Write values:{readable_field:{ref:"Feature.ledger_id"} or {expr:{op:"subtract",args:[{ref:"..."},{ref:"..."}]}} or {value:number,source:"chosen",reason:"...",unit:"mm"}} and override_defaults:{} for operator defaults. Supply required fields below. Relation numeric defaults can be set in values. Expressions use ledger or parameter refs only; ops add/subtract/multiply/divide/min/max. Range endpoints: Feature.entry.min/max. Counts are dimensionless: omit unit. Interpret relative requirements explicitly here.',
}


def examples(stage):
    from .examples import render

    return render(stage)


SYSTEM = "You are a mechanical CAD agent. Think briefly, then call write exactly once with a short JSON object. Acceptance automatically advances the stage. Units mm/degree unless stated. Keep derived and chosen decisions explicit."


def components(env, repairs=()):
    from .interface import card_lines

    s = env.state
    stage = s.stage
    todo = "Complete " + stage + " only."
    if stage in ("RECALL_COARSE", "RECALL_FINE"):
        todo += " Feature IDs: " + ", ".join(
            f["id"] + ":" + f["term"] for f in s.design
        )
    if stage == "RELATION":
        todo = (
            "Assign relations to exactly these issued node IDs: "
            + ", ".join(n["id"] for n in s.nodes)
            + ". Preserve your existing intent when repairing the indicated edge."
        )
    if stage == "PARAM":
        todo += (
            " Use required readable field names below; derived fields are read-only."
        )
    return {
        "stage": "STAGE " + stage + "\n" + INSTRUCTIONS[stage],
        "cards": card_lines(env),
        "examples": "\n".join(
            "EXAMPLE "
            + r["example"]
            + "\nREQUIREMENT "
            + r["synthetic_requirement"]
            + "\nPREVIOUS GRAPH\n"
            + r["previous_graph"]
            + "\nWRITE "
            + compact(r["write"])
            for r in examples(stage)
        ),
        "requirement": s.prompt,
        "graph": env.memory(),
        "todo": todo,
        "repairs": "\n".join(list(repairs)[-3:]),
    }


def messages(env, repairs=()):
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": "\n".join(
                k.upper() + "\n" + v for k, v in components(env, repairs).items()
            ),
        },
    ]


def graph_memory(s):
    lines = []
    for f in s.design:
        lines.append(f"{f['id']} | feature | term={f['term']} shape={f['shape']}")
        for a in f["ledger"]:
            lines.append(
                f"{f['id']}.{a['id']} | {a['kind']} | value={compact(a['value'])} unit={a.get('unit')}"
            )
    for fid, c in s.coarse.items():
        lines.append(f"{fid} | candidates | {compact(c)}")
    from .interface import presented

    for n in s.nodes:
        flat = presented("RECALL_FINE", {"nodes": [n]})["nodes"][0]
        options = {k: v for k, v in flat.items() if k not in ("id", "op", "implements")}
        lines.append(
            f"{n['id']} | {n['op']} | implements={','.join(n['implements'])} options={compact(options)}"
        )
    from .bindings import topology_projection, readable

    for nid, r in s.relations.items():
        for item in r["relations"]:
            name, fields = next(iter(item.items()))
            lines.append(
                nid + " | " + name + " | " + compact(topology_projection(name, fields))
            )
    for field, a in s.values.items():
        lines.append(readable(field) + " | parameter | " + compact(a))
    return "\n".join(lines) or "(empty graph)"
