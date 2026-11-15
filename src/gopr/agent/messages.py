"""Compact, stateless request assembly; no model client or private asset access."""

from copy import deepcopy


STAGE_TEXT = {
    "DESIGN": (
        "Decompose the requirement into engineering features. Do not select operation IDs or ports yet. "
        'write {"features":[...]}. Each feature has id, term, shape, existence, dimensions, optional constraints, attachment, position, extent, copy. '
        'existence is {"source":"stated","quote":"literal excerpt"} or {"source":"chosen","reason":"reason"}. '
        "dimensions is a list of {id,name,scope,value,quote} with optional unit; name comes from the displayed vocabulary, "
        "scope identifies the measurement role using the displayed dimension_scopes when applicable; "
        "A single stated size uses value; value is a JSON number, not a quoted string. A stated interval instead uses min and max with the same quote; both endpoints must be literal quantities in that quote. For an explicit inclusive one-sided bound, use only min (at least/minimum) or only max (at most/maximum), quoting the matching qualifier and quantity together. Omit the absent endpoint, never use null/infinity/zero or duplicate an endpoint. Never replace an interval or bound by a fixed value or midpoint. "
        "If the quoted quantity has no unit, omit unit; the selected field later supplies its canonical mm/degree unit. "
        "If a unit is written in the requirement, include it in the verbatim quote and use a compatible unit. "
        "The system unit convention is not evidence that the unit was written in your quote. "
        "Omit dimensions the requirement does not give. "
        "attachment, position, extent and copy are optional lists; omit them or use []. "
        "When the original requirement does not state an attachment, omit attachment or use []; do not invent a support phrase to fill this field. "
        "An empty attachment list is valid even when the shape suggests a likely host; keep separately stated position or extent facts. "
        "Optional means the constraint is absent, not that a stated constraint may be dropped. "
        "Record attachment, centring/alignment, through/blind extent and repetition when stated; "
        "do not leave those decisions only in existence quotes. "
        "Describe the actual part shape: an orientation constraint is not another physical feature. "
        "Keep each size on the physical feature it measures; a height or length is not a separate feature. "
        "Keep stated intervals and explicit inclusive bounds in min/max dimensions, or preserve them as quoted constraints; do not turn an endpoint or a calculation into a fixed stated size. "
        "Each list item is {id,value,quote}; value is text, boolean or an explicit count, not an object. "
        "A stated qualitative value must follow from the actual requirement excerpt: do not add guessed centring, alignment or through extent. "
        "Quotes come only from the actual requirement, never from the synthetic example. Leave unstated placements for RELATION and unstated sizes for PARAM. "
        'Relative, calculated, strict-inequality or otherwise unrepresented constraints belong in constraints:[{id,text,quote,target_stage:"PARAM" or "RELATION"}]. Preserve the quoted relationship as text; no calculation or selected size is executed in DESIGN. '
        "A one-sided bound has no second literal endpoint: use only its explicit min or max as described above, or preserve the bound in quoted constraints. "
        "Do not use null, infinity, zero or a copied endpoint to fill a missing bound; do not use value:null for an unstated size. "
        "A necessary unstated structural feature/copy uses source=chosen and reason, not a fabricated quote. "
        "Sizes not stated are selected in PARAM. Use next after the complete feature list is written."
    ),
    "RECALL_COARSE": (
        "For every design feature choose 1–3 operation IDs from the complete index. "
        'write {"choices":{"D1":{"candidates":["op_id"]}}}. '
        'If none is supported use {"unsupported":true,"reason":"capability gap"}. '
        "Do not write nodes, parameter values, relations or ports. next opens the selected and neighboring cards."
    ),
    "RECALL_FINE": (
        "Select the operation and discrete variant for each designed feature using the expanded cards. "
        'write {"nodes":[{"id":"N1","implements":["D1"],"op":"op_id","variant":{}}],'
        '"unsupported":[{"feature":"D2","reason":"capability gap"}]}. '
        "Every design feature must be implemented or explicitly unsupported. "
        "Variants identify branches and structural choices, not numerical sizes. "
        "Do not create undesigned features; back to DESIGN if the decomposition must change. Then next."
    ),
    "RELATION": (
        "Connect every issued node: placement, host, extent, replication and target edges. "
        'write {"nodes":{"N1":{"relations":[]},"N2":{"relations":[{"on_face":{"face":"N1.top"}}]}}}. '
        'Use the actual relation inputs in the cards. Numeric facts use {"ref":"D1.q1"}; '
        'unknown numeric inputs use {"field":"N2.relations.0.on_face.at.0"} and are filled in PARAM. '
        "Use an empty relation list only for the additive base. "
        "Declared ports are conditional interfaces; physical availability is checked on the real build. Then next."
    ),
    "PARAM": (
        'Fill only the displayed writable fields. write {"values":{field_id:value_record},"override_defaults":{}}. '
        'A chosen value record has value (number), source="chosen", reason (engineering reason), and unit if applicable. '
        'A source fact is {"ref":"D1.q1"}; an explicit calculation is '
        '{"expr":{"op":"subtract","args":[{"ref":"D1.q1"},{"ref":"D1.q2"}]}}. '
        "Never rewrite stated or derived fields. To replace a default use override_defaults with a chosen value/reason. "
        "A displayed range is conditional; unavailable ranges do not authorize arbitrary values. "
        "next compiles and builds when all required fields are ready."
    ),
    "BUILD": (
        "Inspect the public build result against the original requirement. "
        "For a failure use back to the responsible stage, then revise explicit decisions. "
        "Do not reinterpret a system failure as a missing capability. "
        "finish with status=complete only when the built part meets your interpretation; "
        "otherwise report unsupported with a reason. Independent evaluation is separate."
    ),
}

# The same independent synthetic blank is used by every model. These are
# interface examples, never answers assembled from development/private cases.


def design_schema():
    """Publish the existing State contract; do not coerce model values."""
    identifier = {"type": "string", "pattern": "^[A-Za-z][A-Za-z0-9_]*$"}
    text = {"type": "string", "minLength": 1}

    def obj(properties, required):
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    existence = obj(
        {"source": {"enum": ["stated", "chosen"]}, "quote": text, "reason": text},
        ["source"],
    )
    existence["allOf"] = [
        {
            "if": {"properties": {"source": {"const": "stated"}}},
            "then": {"required": ["quote"]},
        },
        {
            "if": {"properties": {"source": {"const": "chosen"}}},
            "then": {"required": ["reason"]},
        },
    ]
    dimension = obj(
        {
            "id": identifier,
            "name": text,
            "scope": text,
            "value": {"type": "number"},
            "min": {"type": "number"},
            "max": {"type": "number"},
            "quote": text,
            "unit": text,
            "quote_start": {"type": "integer", "minimum": 0},
            "source": {"const": "stated"},
        },
        ["id", "name", "quote"],
    )
    dimension["oneOf"] = [
        {
            "required": ["value"],
            "not": {"anyOf": [{"required": ["min"]}, {"required": ["max"]}]},
        },
        {
            "anyOf": [{"required": ["min"]}, {"required": ["max"]}],
            "not": {"required": ["value"]},
        },
    ]
    constraint = obj(
        {
            "id": identifier,
            "text": text,
            "quote": text,
            "quote_start": {"type": "integer", "minimum": 0},
            "target_stage": {"enum": ["PARAM", "RELATION"]},
        },
        ["id", "text", "quote", "target_stage"],
    )
    properties = {
        "id": identifier,
        "term": text,
        "shape": text,
        "existence": existence,
        "dimensions": {"type": "array", "items": dimension},
        "constraints": {"type": "array", "items": constraint},
    }
    for group in ("attachment", "position", "extent", "copy"):
        item = obj(
            {
                "id": identifier,
                "value": {},
                "quote": text,
                "source": {
                    "enum": ["stated", "chosen"] if group == "copy" else ["stated"]
                },
                "reason": text,
                "unit": text,
                "quote_start": {"type": "integer", "minimum": 0},
            },
            ["id", "value"],
        )
        stated = {
            "required": ["quote"],
            "properties": {"value": {"type": ["string", "boolean", "number"]}},
        }
        item["allOf"] = [
            {
                "if": {
                    "properties": {"source": {"const": "chosen"}},
                    "required": ["source"],
                },
                "then": {"required": ["reason"]},
                "else": stated,
            }
        ]
        properties[group] = {
            "type": "array",
            "items": item,
            "description": "Optional list; omit or use []. Never object/null.",
        }
    return {
        "type": "array",
        "minItems": 1,
        "items": obj(properties, ["id", "term", "shape", "existence"]),
    }


def tools(stage="DESIGN"):
    # XML tool parsers need concrete top-level types: absent properties become
    # strings even when the model emits a JSON array/object inside <parameter>.
    # State remains the authority for nested fields and engineering semantics.
    write_types = {
        "DESIGN": ({"features": "array"}, ("features",)),
        "RECALL_COARSE": ({"choices": "object"}, ("choices",)),
        "RECALL_FINE": ({"nodes": "array", "unsupported": "array"}, ("nodes",)),
        "RELATION": ({"nodes": "object"}, ("nodes",)),
        "PARAM": ({"values": "object", "override_defaults": "object"}, ()),
        "BUILD": ({}, ()),
    }
    types, required = write_types[stage]
    write_properties = {
        name: {
            "type": kind,
            **({"items": {"type": "object"}} if kind == "array" else {}),
        }
        for name, kind in types.items()
    }
    if stage == "DESIGN":
        write_properties["features"] = design_schema()

    def fn(name, description, properties, required=()):
        return {
            "type": "function",
            "function": {
                "name": name,
                "description": description,
                "parameters": {
                    "type": "object",
                    "properties": properties,
                    "required": list(required),
                    "additionalProperties": False,
                },
            },
        }

    read_what = {"type": "string"}
    read_description = "Query the current stage: state, facts, index or a card."
    if stage == "DESIGN":
        read_what["enum"] = ["state", "facts", "catalog"]
        read_description = "Query DESIGN: state, facts or catalog. These are the only current-stage read views."
    result = [
        fn("read", read_description, {"what": read_what}, ("what",)),
        fn("write", "Write the current stage JSON object.", write_properties, required),
        fn("next", "Validate and advance; entering BUILD executes the part.", {}),
        fn(
            "back",
            "Return to an earlier stage; a write invalidates dependent decisions.",
            {"stage": {"type": "string", "enum": list(STAGE_TEXT)}},
            ("stage",),
        ),
        fn(
            "finish",
            "Record your completion or unsupported decision.",
            {
                "status": {"type": "string", "enum": ["complete", "unsupported"]},
                "reason": {"type": "string"},
            },
            ("status", "reason"),
        ),
    ]
    return result


def count_qwen(tokenizer, messages, tool_schema, *, thinking):
    """Count the real token sequence, never BatchEncoding keys or batch count."""
    ids = tokenizer.apply_chat_template(
        deepcopy(messages),
        tools=deepcopy(tool_schema),
        tokenize=True,
        add_generation_prompt=True,
        enable_thinking=thinking,
    )
    if hasattr(ids, "input_ids"):
        ids = ids.input_ids
    elif isinstance(ids, dict):
        ids = ids["input_ids"]
    if hasattr(ids, "tolist"):
        ids = ids.tolist()
    if isinstance(ids, (list, tuple)) and ids and isinstance(ids[0], (list, tuple)):
        if len(ids) != 1:
            raise ValueError("expected one tokenized request")
        ids = ids[0]
    if not isinstance(ids, (list, tuple)) or any(type(x) is not int for x in ids):
        raise ValueError("tokenizer did not return input token IDs")
    return len(ids)
