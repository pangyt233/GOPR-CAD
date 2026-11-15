"""Actor syntax only: topology projections and bijective readable numeric names.

Native schemas, validation, host choices and build semantics stay authoritative.
"""

from copy import deepcopy
import re
from gopr.oplib.errors import LibraryError


def topology_fields(name, fields):
    """Expand explicit shallow structural choices to native deferred skeletons."""
    f = deepcopy(fields)
    if name == "on_face" and not any(k in f for k in ("at", "angle")):
        origin = f.pop("origin", None)
        a, b = f.pop("from_u", None), f.pop("from_v", None)

        def selector(v):
            return {"between": v} if isinstance(v, list) else v

        if a is not None or b is not None:
            if a is None or b is None or origin is not None:
                raise LibraryError(
                    "RELATION.on_face",
                    "both from_u/from_v, or origin:center, or face-local coordinates",
                    fields,
                )
            f["at"] = {"from": [selector(a), selector(b)], "offset": [None, None]}
        elif origin is None:
            f["at"] = [None, None]
        elif origin != "center":
            raise LibraryError("RELATION.on_face.origin", "center", origin)
    elif name == "on_surface" and "from" in f:
        if "station" in f:
            raise LibraryError(
                "RELATION.on_surface", "from or station:middle, not both", fields
            )
        f["station"] = {"from": f.pop("from"), "distance": None}
    elif name == "on_edge" and "position" in f:
        if "at" in f:
            raise LibraryError(
                "RELATION.on_edge", "position or legacy at, not both", fields
            )
        position = f.pop("position")
        if position not in ("middle", "distance"):
            raise LibraryError(
                "RELATION.on_edge.position", "middle or distance", position
            )
        f["at"] = "middle" if position == "middle" else None
    elif name == "pattern_linear" and "layout" in f:
        layout = f.pop("layout")
        if any(k in f for k in ("count", "spacing")):
            raise LibraryError(
                "RELATION.pattern_linear", "layout only; numbers in PARAM", fields
            )
        if layout == "grid":
            f.update(count=[None, None], spacing=[None, None])
        elif layout == "line":
            f.update(count=None, spacing=None)
        else:
            raise LibraryError("RELATION.pattern_linear.layout", "line or grid", layout)
        if f.get("direction") == "vector":
            f["direction"] = [None, None]
    return f


def topology_projection(name, fields):
    """Project an existing public/canonical decision, moving no numeric values."""
    f = deepcopy(fields)
    if name == "edges" and isinstance(f, list):
        return {"selectors": f}
    if name == "on_face":
        at = f.pop("at", None)
        f.pop("angle", None)
        if at is None:
            f["origin"] = "center"
        elif isinstance(at, dict):
            f["from_u"], f["from_v"] = at["from"]
            for k in ("from_u", "from_v"):
                if isinstance(f[k], dict) and set(f[k]) == {"between"}:
                    f[k] = f[k]["between"]
    elif name == "on_surface":
        f.pop("angle", None)
        if isinstance(f.get("station"), dict):
            f["from"] = f.pop("station")["from"]
    elif name == "on_edge":
        at = f.pop("at", "middle")
        f["position"] = "middle" if at == "middle" else "distance"
    elif name == "pattern_linear":
        f["layout"] = "grid" if isinstance(f.pop("count", None), list) else "line"
        f.pop("spacing", None)
        if isinstance(f.get("direction"), list):
            f["direction"] = "vector"
    elif name == "pattern_polar":
        for k in ("count", "pcd", "start_angle", "span"):
            f.pop(k, None)
    return f


def readable(path):
    if ".params." in path:
        return path.replace(".params.", ".", 1)
    m = re.match(r"^([^.]+)\.relations\.\d+\.([^.]+)(?:\.(.*))?$", path)
    if not m:
        return path
    node, rel, tail = m.groups()
    tail = tail or ""
    if rel == "on_surface":
        tail = {"station.distance": "station"}.get(tail, tail)
    elif rel == "on_face":
        tail = {"at.0": "u", "at.1": "v", "at.offset.0": "u", "at.offset.1": "v"}.get(
            tail, tail
        )
    elif rel == "on_edge":
        tail = {"at": "edge_distance"}.get(tail, tail)
    elif rel.startswith("pattern_"):
        tail = "pattern." + tail
        tail = re.sub(r"\.0$", ".u", tail)
        tail = re.sub(r"\.1$", ".v", tail)
    else:
        tail = rel + ("." + tail if tail else "")
    return node + ("." + tail if tail else "")


def field_names(env):
    prepared = env.prepared()
    paths = set(prepared.pending) | set(prepared.provenance)
    forward = {p: readable(p) for p in paths}
    inverse = {}
    for path, name in forward.items():
        if name in inverse and inverse[name] != path:
            raise LibraryError(
                "PARAM.fields", "unambiguous readable name", name, [inverse[name], path]
            )
        inverse[name] = path
    return forward, inverse


def parameter_payload(payload, env):
    """Map keys and expression references, never values or source decisions."""
    _, inverse = field_names(env)

    def walk(v):
        if isinstance(v, dict):
            return {
                k: (inverse.get(x, x) if k == "ref" and isinstance(x, str) else walk(x))
                for k, x in v.items()
            }
        if isinstance(v, list):
            return [walk(x) for x in v]
        return deepcopy(v)

    result = walk(payload)
    for channel in ("values", "override_defaults"):
        if isinstance(result.get(channel), dict):
            mapped = {}
            for name, value in result[channel].items():
                path = inverse.get(name, name)
                if path in mapped:
                    raise LibraryError(
                        "PARAM." + channel, "one value per readable field", name
                    )
                # Nullish spelling is dimensionless only; real units are untouched.
                if (
                    isinstance(value, dict)
                    and isinstance(value.get("unit"), str)
                    and value["unit"].casefold() in ("none", "null")
                ):
                    from .lower import _unit

                    schema = numeric_schema(path, env.state, env.cards)
                    if (
                        schema.get("type") in ("number", "integer")
                        and _unit(path, schema) is None
                    ):
                        value = {**value, "unit": None}
                mapped[path] = value
            result[channel] = mapped
    return result


def present_parameters(payload, env):
    forward, _ = field_names(env)

    def walk(v):
        if isinstance(v, dict):
            return {
                k: (forward.get(x, x) if k == "ref" and isinstance(x, str) else walk(x))
                for k, x in v.items()
            }
        if isinstance(v, list):
            return [walk(x) for x in v]
        return deepcopy(v)

    p = walk(payload)
    for channel in ("values", "override_defaults"):
        if isinstance(p.get(channel), dict):
            p[channel] = {forward.get(k, k): v for k, v in p[channel].items()}
    return p


def write_canonical(env, payload):
    """Relocated PARAM decisions still enter the unchanged native numeric leaf.

    Native relation defaults accept source atoms at the relation leaf, while
    operator defaults use override_defaults. This adapter changes stage syntax,
    not that rule. Commit the candidate state only after the original checker.
    """
    if env.state.stage != "PARAM" or not isinstance(payload.get("values", {}), dict):
        return env.write(payload)
    candidate = type(env)(env.state.prompt, env.cards)
    candidate.state = deepcopy(env.state)
    p = deepcopy(payload)
    prepared = env.prepared()
    for path, atom in list(p.get("values", {}).items()):
        if (
            ".relations." not in path
            or prepared.readonly.get(path, {}).get("source") != "default"
        ):
            continue
        m = re.match(r"^([^.]+)\.relations\.(\d+)\.(.+)$", path)
        if not m:
            continue
        node, index, tail = m.groups()
        cursor = candidate.state.relations[node]["relations"][int(index)]
        keys = tail.split(".")
        for k in keys[:-1]:
            if isinstance(cursor, list):
                cursor = cursor[int(k)]
            else:
                cursor = cursor.setdefault(k, {})
        if isinstance(cursor, list):
            cursor[int(keys[-1])] = deepcopy(atom)
        else:
            cursor[keys[-1]] = deepcopy(atom)
        del p["values"][path]
    candidate.write(p)
    env.state = candidate.state


def numeric_schema(path, state, cards):
    """Look up an active field in the registered spec without inferring values."""
    if hasattr(cards, "parameter_schema"):
        return cards.parameter_schema(path, state)
    node = path.split(".")[0]
    op = next((n["op"] for n in state.nodes if n["id"] == node), None)
    if op is None:
        return {}
    if ".params." in path:
        tail = path.split(".params.", 1)[1].split(".")
        schema = {"type": "object", "properties": cards.library.ops[op].params}
    elif ".relations." in path:
        tail = path.split(".relations.", 1)[1].split(".")[1:]
        relation = tail.pop(0)
        if relation not in cards.library.relations:
            return {}
        schema = {
            "type": "object",
            "properties": cards.library.relations[relation].params,
        }
    else:
        return {}
    for key in tail:
        if "one_of" in schema:
            possible = [
                b
                for b in schema["one_of"]
                if key in b.get("properties", {})
                or key.isdigit()
                and b.get("type") == "array"
            ]
            if len(possible) != 1:
                return {}
            schema = possible[0]
        if schema.get("type") == "array":
            schema = schema["items"]
        else:
            schema = schema.get("properties", {}).get(key, {})
    if "one_of" in schema:
        options = [
            b for b in schema["one_of"] if b.get("type") in ("number", "integer")
        ]
        if len(options) == 1:
            schema = options[0]
    return schema


def relation_schema(env):
    from .interface import structural_schema

    rows = []
    base = {"node": {"type": "string"}, "relation": {"enum": ["base"]}}
    rows.append(
        {
            "type": "object",
            "properties": base,
            "required": ["node", "relation"],
            "additionalProperties": False,
        }
    )
    skips = {
        "on_face": {"at", "angle"},
        "on_surface": {"station", "angle"},
        "on_edge": {"at"},
        "pattern_linear": {"count", "spacing", "direction"},
        "pattern_polar": {"count", "pcd", "start_angle", "span"},
    }
    allowed = {
        r["id"]
        for r in env.cards.relation(sorted({n["op"] for n in env.state.nodes}))[
            "relations"
        ]
    }
    for name, spec in env.cards.library.relations.items():
        if name not in allowed:
            continue
        omitted = skips.get(name, set())
        props = {"node": {"type": "string"}, "relation": {"enum": [name]}}
        props.update(
            {
                k: structural_schema(v)
                for k, v in spec.params.items()
                if k not in omitted
            }
        )
        required = ["node", "relation"] + [
            k
            for k, v in spec.params.items()
            if k not in omitted and v.get("required", True) and "default" not in v
        ]
        if name == "on_face":
            ref = structural_schema(
                spec.params["at"]["one_of"][1]["properties"]["from"]["items"]
            )
            props.update(from_u=ref, from_v=ref, origin={"enum": ["center"]})
            # A two-port between selector has a shallow list spelling too.
            for key in ("from_u", "from_v"):
                props[key] = {
                    "anyOf": [
                        ref,
                        {
                            "type": "array",
                            "items": {"type": "string"},
                            "minItems": 2,
                            "maxItems": 2,
                        },
                    ]
                }
        elif name == "on_surface":
            props.update(
                {
                    "from": structural_schema(
                        spec.params["station"]["one_of"][1]["properties"]["from"]
                    ),
                    "station": {"enum": ["middle"]},
                }
            )
        elif name == "on_edge":
            props["position"] = {"enum": ["middle", "distance"]}
        elif name == "pattern_linear":
            props.update(
                layout={"enum": ["line", "grid"]},
                direction={"enum": ["u", "v", "axis", "vector"]},
            )
            required.append("layout")
        rows.append(
            {
                "type": "object",
                "properties": props,
                "required": required,
                "additionalProperties": False,
            }
        )
    return {
        "type": "object",
        "properties": {"edges": {"type": "array", "items": {"anyOf": rows}}},
        "required": ["edges"],
        "additionalProperties": False,
    }
