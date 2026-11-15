"""Lossless interaction-to-canonical mappings. No intent, hosts or values inferred."""

from copy import deepcopy
from gopr.oplib.errors import LibraryError


def variant_value(value, schema, path="RECALL_FINE.option"):
    if isinstance(value, str):
        # A named empty structural branch, selected explicitly by the model.
        for branch in schema.get("one_of", []):
            props = branch.get("properties", {})
            if set(props) == {value} and branch.get("required") == [value]:
                child = props[value]
                if child.get("type") == "object":
                    return {value: {}}
                if child.get("type") in ("number", "integer"):
                    return {value: None}
    if schema.get("type") == "object" and not isinstance(value, dict):
        raise LibraryError(
            path, "object with fields " + ",".join(schema.get("properties", {})), value
        )
    if schema.get("type") == "array" and not isinstance(value, list):
        raise LibraryError(path, "explicit list skeleton", value)
    if isinstance(value, dict):
        props = schema.get("properties", {})
        return {
            k: variant_value(v, props.get(k, {}), path + "." + k)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [
            variant_value(v, schema.get("items", {}), path + "." + str(i))
            for i, v in enumerate(value)
        ]
    return deepcopy(value)


def canonical(stage, payload, cards, state=None):
    from .tool_json import form_payload

    p = form_payload(stage, payload)
    if stage == "RECALL_COARSE" and "choices" not in p:
        unsupported = p.pop("unsupported", [])
        if not isinstance(unsupported, list):
            raise LibraryError(
                "unsupported", "list of feature/reason objects", unsupported
            )
        choices = {
            k: {"candidates": v} if isinstance(v, list) else v for k, v in p.items()
        }
        for item in unsupported:
            if not isinstance(item, dict) or set(item) != {"feature", "reason"}:
                raise LibraryError("unsupported", "{feature,reason}", item)
            if item["feature"] in choices:
                raise LibraryError(
                    "unsupported", "feature selected or unsupported once", item
                )
            choices[item["feature"]] = {"unsupported": True, "reason": item["reason"]}
        return {"choices": choices}
    if stage == "RECALL_FINE" and isinstance(p.get("nodes"), list):
        for n in p["nodes"]:
            if isinstance(n, dict):
                extra = {
                    k: n[k] for k in set(n) - {"id", "op", "implements", "variant"}
                }
                if extra:
                    if "variant" in n:
                        raise LibraryError(
                            "RECALL_FINE.nodes",
                            "flat structural fields or legacy variant, not both",
                            n,
                        )
                    for k in extra:
                        n.pop(k)
                    n["variant"] = extra
            if (
                isinstance(n, dict)
                and n.get("op") in cards.library.ops
                and isinstance(n.get("variant"), dict)
            ):
                params = cards.library.ops[n["op"]].params
                n["variant"] = {
                    k: variant_value(
                        v, params.get(k, {}), str(n.get("id", "node")) + "." + k
                    )
                    for k, v in n.get("variant", {}).items()
                }
    if stage == "RELATION" and "edges" in p:
        if set(p) != {"edges"} or not isinstance(p["edges"], list):
            raise LibraryError("RELATION.edges", "list of edge objects", p)
        nodes = {}
        bases = set()
        for i, edge in enumerate(p["edges"]):
            if not isinstance(edge, dict) or not {"node", "relation"} <= set(edge):
                raise LibraryError(
                    f"RELATION.edges[{i}]", "{node,relation,...card fields}", edge
                )
            n, rel = edge["node"], edge["relation"]
            if not isinstance(n, str) or not isinstance(rel, str):
                raise LibraryError("RELATION.edges", "string node and relation", edge)
            fields = {k: v for k, v in edge.items() if k not in ("node", "relation")}
            from .bindings import topology_fields

            fields = topology_fields(rel, fields)
            if rel == "base":
                if fields or n in nodes:
                    raise LibraryError(
                        "RELATION.edges",
                        "one explicit base edge without other relations",
                        edge,
                    )
                bases.add(n)
                nodes[n] = {"relations": []}
            else:
                if n in bases:
                    raise LibraryError(
                        "RELATION.edges", "base or relations, not both", edge
                    )
                nodes.setdefault(n, {"relations": []})["relations"].append(
                    {rel: fields}
                )
        from .port_aliases import transform

        return transform({"nodes": nodes}, state, cards)
    if stage == "RELATION":
        from .port_aliases import transform

        return transform(p, state, cards)
    if stage == "PARAM" and state is not None:
        from .plan import PlanEnvironment
        from .bindings import parameter_payload

        env = PlanEnvironment(state.prompt, cards)
        env.state = state
        p = parameter_payload(p, env)
    return p


def _ordered_options(value):
    """Canonical option mappings have no semantic key order; paths/lists do."""
    if isinstance(value, dict):
        return {key: _ordered_options(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [_ordered_options(item) for item in value]
    return value


def presented(stage, payload, env=None):
    p = deepcopy(payload)
    if stage == "RECALL_COARSE":
        result = {}
        unsupported = []
        for fid, choice in p["choices"].items():
            if choice.get("unsupported"):
                unsupported.append({"feature": fid, "reason": choice["reason"]})
            else:
                result[fid] = choice["candidates"]
        if unsupported:
            result["unsupported"] = unsupported
        return result
    if stage == "RECALL_FINE":
        for n in p["nodes"]:
            for key, value in _ordered_options(n.pop("variant", {})).items():
                if (
                    isinstance(value, dict)
                    and len(value) == 1
                    and next(iter(value.values())) in ({}, None)
                ):
                    value = next(iter(value))
                n[key] = value
    if stage == "RELATION":
        edges = []
        for nid, row in p["nodes"].items():
            if not row["relations"]:
                edges.append({"node": nid, "relation": "base"})
            for item in row["relations"]:
                rel, fields = next(iter(item.items()))
                from .bindings import topology_projection

                edges.append(
                    {"node": nid, "relation": rel, **topology_projection(rel, fields)}
                )
        return {"edges": edges}
    if stage == "PARAM" and env:
        from .bindings import present_parameters

        return present_parameters(p, env)
    return p


def structural_schema(schema):
    """Public fine-recall shape: numerical slots stay for PARAM, no new defaults."""
    if "one_of" in schema:
        choices = []
        for branch in schema["one_of"]:
            props = branch.get("properties", {})
            if branch.get("type") == "object" and len(props) == 1:
                name, child = next(iter(props.items()))
                projected = structural_schema(child)
                if (
                    not projected.get("properties")
                    and child.get("type") == "object"
                    or child.get("type") in ("number", "integer")
                ):
                    choices.append({"type": "string", "enum": [name]})
                    continue
            choices.append(structural_schema(branch))
        return {"anyOf": choices}
    kind = schema.get("type")
    if kind == "reference":
        return {"type": "string", "description": signature(schema)}
    if kind in ("number", "integer"):
        return {"type": "null"}
    if kind == "array":
        out = {"type": "array", "items": structural_schema(schema["items"])}
        if "length" in schema:
            out.update(minItems=schema["length"], maxItems=schema["length"])
        for src, dest in (("min_items", "minItems"), ("max_items", "maxItems")):
            if src in schema:
                out[dest] = schema[src]
        return out
    if kind == "object":
        props = {
            k: structural_schema(v)
            for k, v in schema.get("properties", {}).items()
            if v.get("type") not in ("number", "integer")
        }
        return {
            "type": "object",
            "properties": props,
            "required": [k for k in schema.get("required", []) if k in props],
            "additionalProperties": False,
        }
    return {k: schema[k] for k in ("type", "enum") if k in schema}


def native_structure(schema, branch=False):
    """Project new-op skeletons without unexpandable nested string aliases.

    This is syntax only. Numerical leaves remain null; the submitted branch
    and list skeleton stay explicit.
    """
    if "one_of" in schema:
        return {"anyOf": [native_structure(x, True) for x in schema["one_of"]]}
    kind = schema.get("type")
    if kind in ("number", "integer"):
        return {"type": "null"}
    if kind == "object":
        original = schema.get("properties", {})
        properties = {k: native_structure(v) for k, v in original.items()}
        required = [
            k
            for k in schema.get("required", [])
            if branch or original[k].get("type") not in ("number", "integer")
        ]
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }
    if kind == "array":
        out = {"type": "array", "items": native_structure(schema["items"])}
        for src, dst in [("min_items", "minItems"), ("max_items", "maxItems")]:
            if src in schema:
                out[dst] = schema[src]
        if "length" in schema:
            out.update(minItems=schema["length"], maxItems=schema["length"])
        return out
    return {k: schema[k] for k in ("type", "enum") if k in schema}


def fine_node_schema(env):
    c = env.cards
    chosen = sorted(
        {op for row in env.state.coarse.values() for op in row.get("candidates", [])}
    )
    rows = []
    for op in c.neighbors(chosen):
        project = (
            native_structure
            if op in ("gear", "profile", "spring")
            else structural_schema
        )
        props = {
            "id": {"type": "string"},
            "op": {"type": "string", "enum": [op]},
            "implements": {
                "type": "array",
                "items": {
                    "type": "string",
                    "enum": [f["id"] for f in env.state.design],
                },
                "minItems": 1,
            },
        }
        props.update(
            {
                k: project(v)
                for k, v in c.library.ops[op].params.items()
                if v.get("type") not in ("number", "integer")
            }
        )
        rows.append(
            {
                "type": "object",
                "properties": props,
                "required": ["id", "op", "implements"],
                "additionalProperties": False,
            }
        )
    return {"anyOf": rows} if rows else {"type": "object"}


def signature(schema, numbers=True):
    """Compact notation generated only from the operator/relation spec."""
    if "one_of" in schema:
        return "|".join(signature(x, numbers) for x in schema["one_of"])
    if "enum" in schema:
        return "|".join(map(str, schema["enum"]))
    kind = schema.get("type")
    if kind == "object":
        props = schema.get("properties", {})
        if (
            not numbers
            and len(props) == 1
            and schema.get("required") == list(props)
            and next(iter(props.values())).get("type") in ("number", "integer")
        ):
            return "{" + next(iter(props)) + "=null}"
        return (
            "{"
            + ",".join(
                k + "=" + signature(v, numbers)
                for k, v in props.items()
                if numbers or v.get("type") not in ("number", "integer")
            )
            + "}"
        )
    if kind == "array":
        return (
            "["
            + signature(schema["items"], numbers)
            + (f";{schema['length']}" if "length" in schema else "")
            + "]"
        )
    if kind == "reference":
        return "Node.port<" + "|".join(schema.get("port_types", [])) + ">"
    if kind in ("number", "integer"):
        domain = "".join(
            f"{k}:{schema[k]},"
            for k in ("min", "max", "exclusive_min", "exclusive_max")
            if k in schema
        )
        return (
            kind
            + (":" + schema["unit"] if "unit" in schema else "")
            + ("<" + domain.rstrip(",") + ">" if domain else "")
        )
    return kind or "?"


def card_lines(env, use_lines=None):
    s, c = env.state, env.cards
    from .operation_usage import usage as original_usage, numeric_meaning

    def usage(name):
        return (use_lines or {}).get(name, original_usage(name, c))

    if s.stage == "DESIGN":
        return "\n".join(c.design_catalog()["capabilities"])
    if s.stage == "RECALL_COARSE":
        return "\n".join(
            f"{name}: {text} " + usage(name) for name, text in c.index().items()
        )
    if s.stage == "RECALL_FINE":
        chosen = sorted(
            {op for v in s.coarse.values() for op in v.get("candidates", [])}
        )
        lines = []
        for name in c.neighbors(chosen):
            spec = c.library.ops[name]
            variants = [
                k + "=" + signature(v, False)
                for k, v in spec.params.items()
                if v.get("type") not in ("number", "integer")
            ]
            numeric = [
                k
                for k, v in spec.params.items()
                if v.get("type") in ("number", "integer")
            ]
            lines.append(
                f"{name}(options: "
                + (", ".join(variants) or "none")
                + "; numbers in PARAM: "
                + ",".join(numeric)
                + "): "
                + usage(name)
            )
        return "\n".join(lines)
    if s.stage == "RELATION":
        from .port_aliases import table

        routed = c.relation(sorted({n["op"] for n in s.nodes}))
        lines = []
        for op in routed["ops"]:
            lines.append(
                op["id"]
                + " frame="
                + c.library.ops[op["id"]].frame
                + " placement="
                + "|".join(op["placements"])
                + " extent="
                + "|".join(op["extents"])
                + " "
                + usage(op["id"])
            )
        lines.append(table(s, c))
        lines.append(routed["port_status"])
        for rel in routed["relations"]:
            lines.append(relation_line(rel["id"], c) + ": " + rel["meaning"])
        return "\n".join(lines)
    from .bindings import field_names

    forward, _ = field_names(env)
    p = env.prepared()
    lines = [
        numeric_meaning(name, c, use_lines=use_lines)
        for name in sorted({n["op"] for n in s.nodes})
    ]
    from .bindings import numeric_schema
    from .lower import _unit

    lines.append(
        "REQUIRED fields: "
        + ", ".join(
            forward[k]
            + "="
            + signature(numeric_schema(k, s, c))
            + (" dimensionless" if _unit(k, numeric_schema(k, s, c)) is None else "")
            for k in p.pending
            if p.pending[k].get("owner") != "RELATION"
        )
    )
    defaults = {
        forward[name]: {
            k: item[k] for k in ("value", "unit", "source", "status") if k in item
        }
        for name, item in p.readonly.items()
        if item.get("source") in ("default", "derived")
    }
    relation_defaults = {
        forward[k]: defaults[forward[k]]
        for k, v in p.readonly.items()
        if ".relations." in k
        and v.get("source") == "default"
        and numeric_schema(k, s, c).get("type") in ("number", "integer")
    }
    lines.append(
        "OPTIONAL relation defaults (values may replace): " + str(relation_defaults)
    )
    lines.append(
        "Defaults (operator defaults use override_defaults) and read-only derived: "
        + str({k: v for k, v in defaults.items() if k not in relation_defaults})
    )
    return "\n".join(lines)


def relation_line(name, cards, node="B"):
    """One-line topology form, capability details derived from native schemas."""
    params = cards.library.relations[name].params
    skip = {
        "on_face": {"at", "angle"},
        "on_surface": {"station", "angle"},
        "on_edge": {"at"},
        "pattern_linear": {"count", "spacing", "direction"},
        "pattern_polar": {"count", "pcd", "start_angle", "span"},
    }.get(name, set())
    fields = [
        k
        + "="
        + signature(v)
        + ("?" if v.get("required") is False or "default" in v else "")
        for k, v in params.items()
        if k not in skip
    ]
    fields += dict(
        on_face=[
            "from_u/from_v?=port|[port,port] (omit: local u/v in PARAM; origin:center: native centre)"
        ],
        on_surface=["from=port OR station=middle"],
        on_edge=["position?=middle|distance"],
        pattern_linear=["layout=line|grid", "direction?=u|v|axis|vector"],
    ).get(name, [])
    example = {
        "on_face": {"node": "B", "relation": name, "face": "A.top"},
        "on_surface": {
            "node": "B",
            "relation": name,
            "face": "A.side",
            "from": "A.bottom",
        },
        "on_edge": {
            "node": "B",
            "relation": name,
            "edge": {"between": ["A.top", "A.side"]},
        },
        "pattern_linear": {
            "node": "B",
            "relation": name,
            "layout": "line",
            "direction": "u",
        },
        "pattern_polar": {"node": "B", "relation": name, "axis": "A.axis"},
        "edges": {"node": "B", "relation": name, "selectors": ["A.rim_top"]},
        "coaxial": {"node": "B", "relation": name, "axis": "A.axis"},
        "mirror": {"node": "B", "relation": name, "plane": "A.top"},
        "up_to": {"node": "B", "relation": name, "face": "A.top"},
        "through": {"node": "B", "relation": name},
    }[name]
    import json

    example["node"] = node
    return (
        name
        + "("
        + ", ".join(fields)
        + ") example:"
        + json.dumps(example, separators=(",", ":"))
    )
