"""Machine-readable specifications. No agent cards or legacy registry imports."""

from __future__ import annotations
import copy
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
import yaml
from .errors import LibraryError
from .types import PORT_TYPES


class Loader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        result = {}
        for k, v in node.value:
            key = self.construct_object(k, deep=True)
            if not isinstance(key, str):
                raise LibraryError("yaml.key", "string key", key)
            if key in result:
                raise LibraryError(f"yaml.{key}", "one occurrence of key", key)
            result[key] = self.construct_object(v, deep=deep)
        return result


Loader.yaml_implicit_resolvers = {
    k: [(t, r) for t, r in rules if t != "tag:yaml.org,2002:bool"]
    for k, rules in yaml.SafeLoader.yaml_implicit_resolvers.items()
}
Loader.add_implicit_resolver(
    "tag:yaml.org,2002:bool",
    re.compile(r"^(?:true|false|True|False|TRUE|FALSE)$"),
    list("tTfF"),
)


def load_data(path):
    try:
        return yaml.load(Path(path).read_text(), Loader=Loader)
    except LibraryError:
        raise
    except (yaml.YAMLError, UnicodeError) as exc:
        raise LibraryError(
            str(path), "valid YAML mapping", type(exc).__name__
        ) from None


def mapping(value, path):
    if not isinstance(value, dict) or any(not isinstance(k, str) for k in value):
        raise LibraryError(path, "mapping with string keys", value)
    return value


def keys(value, allowed, required, path):
    mapping(value, path)
    missing = sorted(set(required) - value.keys())
    unknown = sorted(value.keys() - set(allowed))
    if missing:
        raise LibraryError(
            path, "required fields " + ", ".join(missing), list(value), allowed
        )
    if unknown:
        raise LibraryError(
            path + "." + unknown[0], "declared field", value[unknown[0]], allowed
        )


def validate_value(value, schema, path):
    """Validate and normalize schema defaults; never infer engineering choices."""
    if "one_of" in schema:
        results = []
        for option in schema["one_of"]:
            try:
                results.append(validate_value(value, option, path))
            except LibraryError:
                pass
        if len(results) != 1:
            raise LibraryError(
                path,
                "exactly one variant",
                value,
                [o.get("tag", str(i)) for i, o in enumerate(schema["one_of"])],
            )
        return results[0]
    typ = schema.get("type")
    valid = {
        "number": lambda: (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and math.isfinite(value)
        ),
        "integer": lambda: isinstance(value, int) and not isinstance(value, bool),
        "boolean": lambda: isinstance(value, bool),
        "string": lambda: isinstance(value, str),
        "reference": lambda: isinstance(value, str),
        "object": lambda: isinstance(value, dict),
        "array": lambda: isinstance(value, (list, tuple)),
    }
    if typ not in valid:
        raise LibraryError(path + ".schema.type", "supported type", typ, valid)
    if not valid[typ]():
        raise LibraryError(path, typ, value, schema.get("enum", ()))
    if "enum" in schema and value not in schema["enum"]:
        raise LibraryError(path, "one of enum", value, schema["enum"])
    if typ in ("number", "integer"):
        for name, predicate, symbol in [
            ("min", lambda x, y: x >= y, ">="),
            ("max", lambda x, y: x <= y, "<="),
            ("exclusive_min", lambda x, y: x > y, ">"),
            ("exclusive_max", lambda x, y: x < y, "<"),
        ]:
            if name in schema and not predicate(value, schema[name]):
                raise LibraryError(path, f"{symbol} {schema[name]}", value)
    if typ == "object":
        properties = schema.get("properties", {})
        keys(value, properties, schema.get("required", []), path)
        result = {}
        for name, child in properties.items():
            if name in value:
                result[name] = validate_value(value[name], child, path + "." + name)
            elif "default" in child:
                result[name] = validate_value(
                    copy.deepcopy(child["default"]), child, path + "." + name
                )
        return result
    if typ == "array":
        if "length" in schema and len(value) != schema["length"]:
            raise LibraryError(path, f"array of length {schema['length']}", value)
        for name, predicate in [
            ("min_items", lambda x, y: x >= y),
            ("max_items", lambda x, y: x <= y),
        ]:
            if name in schema and not predicate(len(value), schema[name]):
                raise LibraryError(path, f"{name} {schema[name]}", value)
        return [
            validate_value(v, schema["items"], f"{path}[{i}]")
            for i, v in enumerate(value)
        ]
    return value


def validate_parameters(raw, schemas, path, allow_missing=()):
    keys(raw, schemas, [], path)
    result = {}
    for name, schema in schemas.items():
        if name in raw:
            result[name] = validate_value(raw[name], schema, path + "." + name)
        elif "default" in schema:
            result[name] = validate_value(
                copy.deepcopy(schema["default"]), schema, path + "." + name
            )
        elif schema.get("required", True) and name not in allow_missing:
            raise LibraryError(
                path + "." + name,
                "required value",
                None,
                [schema.get("type", "variant")],
            )
    return result


@dataclass(frozen=True)
class OpSpec:
    id: str
    effect: str
    semantics: str
    params: dict
    derived: dict
    frame: str
    ports: dict
    placements: tuple
    constraints: tuple = ()
    extents: dict = field(default_factory=dict)

    def port(self, name, path="port"):
        matches = [
            p
            for p in self.ports
            if p == name
            or ("<i>" in p and re.fullmatch(re.escape(p).replace("<i>", r"\d+"), name))
        ]
        if len(matches) != 1:
            raise LibraryError(path, "one declared port", name, self.ports)
        return self.ports[matches[0]]

    @classmethod
    def parse(cls, data, path="op"):
        fields = (
            "id",
            "effect",
            "semantics",
            "params",
            "derived",
            "frame",
            "ports",
            "placements",
            "constraints",
            "extents",
        )
        keys(data, fields, fields[:8], path)
        if not isinstance(data["id"], str) or not re.fullmatch(
            r"[a-z][a-z0-9_]*", data["id"]
        ):
            raise LibraryError(path + ".id", "lowercase identifier", data["id"])
        if data["effect"] not in ("add", "cut", "modify"):
            raise LibraryError(
                path + ".effect", "effect", data["effect"], ["add", "cut", "modify"]
            )
        for key in ("semantics", "frame"):
            if not isinstance(data[key], str) or not data[key].strip():
                raise LibraryError(path + "." + key, "nonempty string", data[key])
        for key in ("params", "derived", "ports"):
            mapping(data[key], path + "." + key)
        for name, port in data["ports"].items():
            if not isinstance(port, dict):
                raise LibraryError(
                    path + ".ports." + name, "declared port type", port, PORT_TYPES
                )
            types = port.get("type")
            types = [types] if isinstance(types, str) else types
            if (
                not isinstance(types, list)
                or not types
                or any(t not in PORT_TYPES for t in types)
            ):
                raise LibraryError(
                    path + ".ports." + name + ".type",
                    "declared port type or variant types",
                    types,
                    PORT_TYPES,
                )
            role = port.get("role")
            roles = {"surface", "datum", "axis", "edges"}
            for typ in types:
                roles &= (
                    {"surface", "datum"}
                    if typ == "plane"
                    else (
                        {"axis"}
                        if typ == "axis"
                        else ({"edges"} if typ == "edges" else {"surface"})
                    )
                )
            if role not in roles:
                raise LibraryError(
                    path + ".ports." + name + ".role",
                    "explicit port evidence role",
                    role,
                    sorted(roles),
                )
            if "edges" in types and not port.get("selectors"):
                raise LibraryError(
                    path + ".ports." + name + ".selectors",
                    "boundary/between definition",
                    None,
                    ["boundary", "between"],
                )
        if not isinstance(data["placements"], list) or any(
            not isinstance(p, str) for p in data["placements"]
        ):
            raise LibraryError(
                path + ".placements", "list of relation identifiers", data["placements"]
            )
        overlap = set(data["params"]) & set(data["derived"])
        if overlap:
            raise LibraryError(
                path + ".derived",
                "derived parameters excluded from input params",
                sorted(overlap),
            )
        if "extents" in data:
            mapping(data["extents"], path + ".extents")
            for relation, field in data["extents"].items():
                if not isinstance(field, str) or field not in data["params"]:
                    raise LibraryError(
                        path + ".extents." + relation,
                        "existing intrinsic size parameter",
                        field,
                        data["params"],
                    )
        return cls(
            **{
                **data,
                "placements": tuple(data["placements"]),
                "constraints": tuple(data.get("constraints", [])),
            }
        )


@dataclass(frozen=True)
class RelationSpec:
    id: str
    category: str
    params: dict
    host_types: tuple
    derives: tuple
    replication_mode: str | None = None
    shorthand: str | None = None

    @classmethod
    def parse(cls, data, path="relation"):
        fields = (
            "id",
            "category",
            "params",
            "host_types",
            "derives",
            "replication_mode",
            "shorthand",
        )
        keys(data, fields, fields[:5], path)
        categories = ("placement", "constraint", "extent", "replication", "target")
        if not isinstance(data["id"], str) or not re.fullmatch(
            r"[a-z][a-z0-9_]*", data["id"]
        ):
            raise LibraryError(path + ".id", "lowercase identifier", data["id"])
        if data["category"] not in categories:
            raise LibraryError(
                path + ".category", "relation category", data["category"], categories
            )
        mapping(data["params"], path + ".params")
        for key in ("host_types", "derives"):
            if not isinstance(data[key], list) or any(
                not isinstance(v, str) for v in data[key]
            ):
                raise LibraryError(path + "." + key, "list of names", data[key])
        if any(t not in PORT_TYPES for t in data["host_types"]):
            raise LibraryError(
                path + ".host_types", "known port types", data["host_types"], PORT_TYPES
            )
        mode = data.get("replication_mode")
        if data["category"] == "replication" and mode not in ("pattern", "mirror"):
            raise LibraryError(
                path + ".replication_mode",
                "replication class",
                mode,
                ["pattern", "mirror"],
            )
        shorthand = data.get("shorthand")
        if shorthand is not None and (
            not isinstance(shorthand, str) or shorthand not in data["params"]
        ):
            raise LibraryError(
                path + ".shorthand",
                "declared parameter receiving the compact input",
                shorthand,
                data["params"],
            )
        return cls(
            data["id"],
            data["category"],
            data["params"],
            tuple(data["host_types"]),
            tuple(data["derives"]),
            mode,
            shorthand,
        )

    def normalize(self, raw, path):
        if self.shorthand is not None and not isinstance(raw, dict):
            raw = {self.shorthand: raw}
        return validate_parameters(raw, self.params, path)


@dataclass(frozen=True)
class Library:
    ops: dict
    relations: dict
    root: Path | None = None


def load_library(root=None):
    root = Path(root) if root else Path(__file__).parent
    ops = {}
    relations = {}
    for folder, parser, target in [
        ("ops", OpSpec, ops),
        ("relations", RelationSpec, relations),
    ]:
        for path in sorted((root / folder).glob("*/spec.yaml")):
            spec = parser.parse(load_data(path), str(path))
            if spec.id != path.parent.name:
                raise LibraryError(
                    str(path) + ".id",
                    "parent directory name",
                    spec.id,
                    [path.parent.name],
                )
            if spec.id in target:
                raise LibraryError(str(path) + ".id", "unique identifier", spec.id)
            target[spec.id] = spec
    for op in ops.values():
        for name in op.placements:
            if name not in relations or relations[name].category not in (
                "placement",
                "target",
            ):
                raise LibraryError(
                    op.id + ".placements",
                    "existing placement/target relation",
                    name,
                    list(relations),
                )
        for name in op.extents or {}:
            if name not in relations or relations[name].category != "extent":
                raise LibraryError(
                    op.id + ".extents",
                    "existing extent relation",
                    name,
                    list(relations),
                )
    return Library(ops, relations, root)
