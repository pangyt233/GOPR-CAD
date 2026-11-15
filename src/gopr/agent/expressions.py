"""Resolve parameter expressions against named graph fields."""

import ast
from copy import deepcopy
import math
import operator
import re

from gopr.oplib.errors import LibraryError
from .state import text
from .bindings import field_names, numeric_schema


def numeric_name(name, params):
    """Only unambiguous spelling aliases of an existing registered numeric field."""
    aliases = {"radius": "r", "diameter": "d", "height": "h"}
    target = aliases.get(name)
    return (
        target
        if name not in params
        and target in params
        and params[target].get("type") in ("number", "integer")
        else name
    )


def _expression(expression, lookup):
    """Small arithmetic language, no eval, calls, indexing, or ambient names."""
    try:
        root = ast.parse(expression, mode="eval")
    except (SyntaxError, ValueError):
        raise LibraryError(
            "PARAM.expression", "number or arithmetic over Node.field", expression
        ) from None
    if sum(1 for _ in ast.walk(root)) > 128:
        raise LibraryError(
            "PARAM.expression", "bounded arithmetic expression", expression
        )
    binary = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
    }

    def walk(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return node.value
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript)):

            def reference_name(n):
                if isinstance(n, ast.Name):
                    return n.id
                if isinstance(n, ast.Attribute):
                    return reference_name(n.value) + "." + n.attr
                if (
                    isinstance(n, ast.Subscript)
                    and isinstance(n.slice, ast.Constant)
                    and type(n.slice.value) is int
                    and n.slice.value >= 0
                ):
                    return reference_name(n.value) + "." + str(n.slice.value)
                raise LibraryError(
                    "PARAM.expression",
                    "Node.field or Node.array[index].field",
                    ast.unparse(n),
                )

            name = reference_name(node)
            if not re.fullmatch(r"[A-Za-z]\w*(?:\.(?:[A-Za-z]\w*|\d+))+", name):
                raise LibraryError("PARAM.expression", "Node.field reference", name)
            return lookup(name)
        if isinstance(node, ast.BinOp) and type(node.op) in binary:
            try:
                return binary[type(node.op)](walk(node.left), walk(node.right))
            except (ZeroDivisionError, OverflowError):
                raise LibraryError(
                    "PARAM.expression", "finite arithmetic result", expression
                ) from None
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            return walk(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        raise LibraryError(
            "PARAM.expression", "arithmetic + - * / and Node.field only", expression
        )

    value = walk(root.body)
    if type(value) not in (int, float) or not math.isfinite(value):
        raise LibraryError("PARAM.expression", "finite number", expression)
    return value


def parameters_payload(payload, env, guides, *, field_map=None):
    from .lower import _unit
    from .plan import normal_unit

    prepared = env.prepared()
    forward, inverse = field_map if field_map is not None else graph_field_names(env)
    entries, why = {}, {}
    for nid, values in payload.items():
        if nid not in {n["id"] for n in env.state.nodes} or not isinstance(
            values, dict
        ):
            raise LibraryError(nid, "issued node with numeric slot patches", values)
        if "why" in values:
            text(values["why"], nid + ".why")
            why[nid] = values["why"]
        for key, value in values.items():
            if key == "why":
                continue
            op = next(n["op"] for n in env.state.nodes if n["id"] == nid)
            key = numeric_name(key, env.cards.library.ops[op].params)
            name = nid + "." + key
            path = inverse.get(name, nid + ".params." + key)
            atom = prepared.readonly.get(path, {})
            if atom.get("owner") == "RELATION" or atom.get("source") == "derived":
                raise LibraryError(
                    name,
                    "read-only relation-derived field; delete this item (null clears it); keep other slots",
                    value,
                    [{nid: {key: None}}],
                )
            schema = numeric_schema(path, env.state, env.cards)
            if schema.get("type") not in ("number", "integer"):
                raise LibraryError(name, "active writable numeric slot", value)
            if any(existing[0] == path for existing in entries.values()):
                raise LibraryError(name, "one submitted name per writable slot", value)
            entries[name] = (path, value, schema)
    resolved, dependencies = {}, {}

    def resolve(name, stack=()):
        if name in stack:
            raise LibraryError(
                name, "acyclic parameter dependencies", list(stack) + [name]
            )
        if name in resolved:
            return resolved[name]
        if name not in entries:
            value = prepared.provenance.get(inverse.get(name, ""), {}).get("value")
            if type(value) not in (int, float):
                raise LibraryError(name, "available parameter value", None)
            return value
        path, raw, schema = entries[name]
        if type(raw) in (int, float) and math.isfinite(raw):
            value = raw
        elif isinstance(raw, str):
            dependencies[name] = []

            def reference(ref):
                dependencies[name].append(ref)
                return resolve(ref, stack + (name,))

            value = _expression(raw, reference)
        else:
            raise LibraryError(name, "finite number or arithmetic expression", raw)
        if (
            schema.get("type") == "integer"
            and isinstance(value, float)
            and value.is_integer()
        ):
            value = int(value)
        resolved[name] = value
        return value

    result, sources = {"values": {}, "override_defaults": {}}, {}
    for name, (path, raw, schema) in entries.items():
        try:
            value = resolve(name)
        except LibraryError as error:
            raise LibraryError(
                name, error.expected, error.actual, error.options
            ) from None
        nid = name.split(".")[0]
        fids = next(n for n in env.state.nodes if n["id"] == nid)["implements"]
        evidence = [
            number
            for fid in fids
            for number in guides.get(fid, {}).get("numbers", [])
            if normal_unit(number["value"], number.get("unit"), name)[0] == value
        ]
        source = (
            "derived" if isinstance(raw, str) else "stated" if evidence else "chosen"
        )
        reason = why.get(nid, "Explicit graph-interface parameter decision.")
        if isinstance(raw, str):
            reason += " Expression: " + raw
        atom = {"value": value, "source": "chosen", "reason": reason}
        unit = _unit(path, schema)
        if unit is not None:
            atom["unit"] = unit
        channel = (
            "override_defaults"
            if prepared.readonly.get(path, {}).get("source") == "default"
            else "values"
        )
        result[channel][path] = atom
        sources[name] = {
            "source": source,
            "submitted": deepcopy(raw),
            "value": value,
            "unit": unit,
            "why": why.get(nid),
            "dependencies": dependencies.get(name, []),
            "evidence": deepcopy(evidence),
        }
        if isinstance(raw, str):
            constants = {
                n.value
                for n in ast.walk(ast.parse(raw, mode="eval"))
                if isinstance(n, ast.Constant) and type(n.value) in (int, float)
            }
            sources[name]["input_evidence"] = [
                deepcopy(number)
                for fid in fids
                for number in guides.get(fid, {}).get("numbers", [])
                if number["value"] in constants
            ]
    return result, sources


def graph_field_names(env):
    """Stable short labels; selected variant branches are implementation detail."""
    forward, old_inverse = field_names(env)
    inverse = dict(old_inverse)
    for path, name in list(forward.items()):
        if ".params." in path:
            nid, tail = path.split(".params.", 1)
            match = re.match(
                r"^(head|bottom|shape|section|corner_chamfer)\.(counterbore|countersink|drill|rect|polygon|v|top|both)\.(.+)$",
                tail,
            )
            if match:
                name = nid + "." + match[1] + "_" + match[3].replace(".", "_")
        if name in inverse and inverse[name] != path:
            raise LibraryError("PARAM.alias", "unique short slot label", name)
        inverse[name] = path
        forward[path] = name
    return forward, inverse
