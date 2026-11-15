"""Stage-specific projections of the operator and relation specifications."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from gopr.oplib.errors import LibraryError
from gopr.oplib.spec import load_data, load_library


PUBLIC = Path(__file__).with_name("public")
STAGES = ("DESIGN", "RECALL_COARSE", "RECALL_FINE", "RELATION", "PARAM", "BUILD")
_OMIT = object()
_FORMAT_NOTES = (
    "Format notation only: fields are JSON keys; optional keys may be omitted; enum/one_of list alternatives. "
    "array_of means write an explicit list; length, when shown, is its exact length. "
    "Do not copy notation keys into the payload. Empty objects and null leave numeric leaves for PARAM."
)
_RELATION_NOTES = (
    _FORMAT_NOTES
    + " port_ref lists allowed port types; write a string Node.port or Node[index].port "
    "using an issued node and declared port (replace <i> in indexed port names with its index). "
    "roles, when present, restrict the port role. Numeric null placeholders may instead cite a DESIGN fact "
    "with {ref:fact_id} or use {field:exact_field_id}; never enter a bare numeric value here."
)


def _leaves(value, prefix=""):
    """Include empty containers: an empty declaration is still a spec field."""
    if isinstance(value, dict) and value:
        for key, child in value.items():
            yield from _leaves(child, prefix + "." + key if prefix else key)
    elif isinstance(value, list) and value:
        for index, child in enumerate(value):
            yield from _leaves(child, f"{prefix}[{index}]")
    else:
        yield prefix


def _object_format(properties, required, *, numbers):
    fields, optional = {}, []
    for name, child in properties.items():
        shape = _write_format(child, numbers=numbers)
        if shape is _OMIT:
            continue
        fields[name] = shape
        if name not in required or "default" in child or "default_from" in child:
            optional.append(name)
    if not fields:
        return {}
    return {"fields": fields, **({"optional": optional} if optional else {})}


def _write_format(schema, *, numbers, branch=False):
    """Only writable structure; numeric signatures stay out of fine recall.

    A numeric branch discriminator (rod's ``line``) must survive as null,
    while numerical object members (arc radius/angle, seat diameter) are omitted
    from recall. Their containing branch still survives as an empty object.
    """
    if "one_of" in schema:
        alternatives = [
            _write_format(item, numbers=numbers, branch=True)
            for item in schema["one_of"]
        ]
        return {"one_of": [item for item in alternatives if item is not _OMIT]}
    kind = schema.get("type")
    if kind in ("number", "integer"):
        return None if numbers else _OMIT
    if kind == "object":
        properties = schema.get("properties", {})
        result = _object_format(properties, schema.get("required", []), numbers=numbers)
        if branch:
            # Required keys discriminate one_of branches even when their values
            # are numerical. Do not disclose deeper numerical object members.
            for key in schema.get("required", []):
                if key not in result.get("fields", {}):
                    result.setdefault("fields", {})[key] = None
        return result
    if kind == "array":
        item = _write_format(schema["items"], numbers=numbers)
        result = {"array_of": None if item is _OMIT else item}
        if "length" in schema:
            result["length"] = schema["length"]
        return result
    if kind == "reference":
        result = {"port_ref": list(schema.get("port_types", []))}
        if schema.get("port_roles"):
            result["roles"] = list(schema["port_roles"])
        return result
    if "enum" in schema:
        return {"enum": deepcopy(schema["enum"])}
    if kind == "boolean":
        return {"enum": [False, True]}
    raise LibraryError(
        "cards.write_format", "public structural schema with explicit choices", kind
    )


class Cards:
    def __init__(self, library=None):
        self.library = library if library is not None else load_library()
        self.metadata = json.loads(
            (PUBLIC / "cards.json").read_text(encoding="utf-8")
        )
        self.field_stages = json.loads(
            (PUBLIC / "field_stages.json").read_text(encoding="utf-8")
        )
        self._raw = {}
        root = self.library.root
        if root is None:
            raise LibraryError("cards.library.root", "public spec directory", None)
        for kind, entries in (
            ("ops", self.library.ops),
            ("relations", self.library.relations),
        ):
            for name in entries:
                path = Path(root) / kind / name / "spec.yaml"
                self._raw[f"{kind}.{name}"] = load_data(path)
        self.validate_coverage()
        for kind, entries in (
            ("ops", self.library.ops),
            ("relations", self.library.relations),
        ):
            if set(self.metadata[kind]) != set(entries):
                raise LibraryError(
                    f"cards.{kind}",
                    "exact public vocabulary",
                    list(self.metadata[kind]),
                    entries,
                )

    def validate_coverage(self):
        """Fail closed if a source changes or any field lacks a stage owner."""
        if set(self.field_stages["specs"]) != set(self._raw):
            raise LibraryError(
                "cards.field_stages",
                "all public specs exactly once",
                list(self.field_stages["specs"]),
                self._raw,
            )
        for key, raw in self._raw.items():
            entry = self.field_stages["specs"][key]
            actual, mapped = set(_leaves(raw)), set(entry["fields"])
            if actual != mapped:
                raise LibraryError(
                    f"cards.field_stages.{key}",
                    "every spec field exactly once",
                    {
                        "missing": sorted(actual - mapped),
                        "unknown": sorted(mapped - actual),
                    },
                )
            for field, stage in entry["fields"].items():
                if stage not in (*STAGES, "INTERNAL"):
                    raise LibraryError(
                        f"cards.field_stages.{key}.{field}",
                        "stage owner",
                        stage,
                        (*STAGES, "INTERNAL"),
                    )
            kind, name = key.split(".", 1)
            source = Path(self.library.root) / kind / name / "spec.yaml"
            digest = sha256(source.read_bytes()).hexdigest()
            if digest != entry["sha256"]:
                raise LibraryError(
                    f"cards.sources.{key}",
                    "reviewed public spec hash",
                    digest,
                    [entry["sha256"]],
                )
        return True

    def sources(self):
        return {
            "basis": deepcopy(self.metadata["basis"]),
            "spec_sha256": {
                key: value["sha256"]
                for key, value in self.field_stages["specs"].items()
            },
        }

    def dimension_names(self):
        return sorted(self.metadata["dimension_names"])

    def dimension_scopes(self):
        """Engineering measurement roles, without exposing operation mappings."""
        scopes = {}
        for mapping in self.metadata["dimension_bindings"].values():
            for item in mapping["native"] + mapping["design_only"]:
                scopes.setdefault(item["name"], set()).add(item["scope"])
        return {name: sorted(values) for name, values in sorted(scopes.items())}

    def dimension_bindings(self, op_id):
        self._op(op_id)
        return deepcopy(self.metadata["dimension_bindings"][op_id])

    def _op(self, name):
        if not isinstance(name, str) or name not in self.library.ops:
            raise LibraryError(
                "cards.op", "registered operator", name, self.library.ops
            )
        return self.library.ops[name]

    def _ids(self, names):
        if isinstance(names, str):
            names = [names]
        if not isinstance(names, (tuple, list)):
            raise LibraryError(
                "cards.candidates", "operator names", names, self.library.ops
            )
        for name in names:
            self._op(name)
        return sorted(set(names))

    def design_catalog(self):
        # Never render raw spec dictionaries, identifiers, parameter signatures,
        # native frames or the metadata's id-keyed structure at this stage.
        return {
            "capabilities": [
                self.metadata["ops"][name]["design"]
                for name in sorted(self.library.ops)
            ],
            "connections": deepcopy(self.metadata["design_connections"]),
            "excluded": deepcopy(self.metadata["excluded"]),
        }

    def index(self):
        """Full, unfiltered coarse index. Compact dict gives one row per op."""
        return {
            name: self.metadata["ops"][name]["index"]
            for name in sorted(self.library.ops)
        }

    def neighbors(self, candidates):
        """Candidates plus direct neighbors; never a transitive expansion."""
        chosen = set(self._ids(candidates))
        expanded = set(chosen)
        for first, second in self.metadata["neighbor_pairs"]:
            if first in chosen:
                expanded.add(second)
            if second in chosen:
                expanded.add(first)
        return sorted(expanded)

    def recall(self, candidates):
        selected = self._ids(candidates)
        expanded = self.neighbors(selected)
        cards = []
        for name in expanded:
            info = self.metadata["ops"][name]
            params = self.library.ops[name].params
            cards.append(
                {
                    "id": name,
                    "meaning": info["meaning"],
                    "variants": deepcopy(info["variants"]),
                    "variant_format": _object_format(
                        params,
                        [
                            key
                            for key, value in params.items()
                            if value.get("required", True)
                        ],
                        numbers=False,
                    ),
                    "boundary": info["boundary"],
                    "neighbors": [n for n in self.neighbors([name]) if n != name],
                    **({"evidence": info["evidence"]} if "evidence" in info else {}),
                }
            )
        return {
            "candidates": selected,
            "expanded": expanded,
            "cards": cards,
            "format_notes": _FORMAT_NOTES
            + " In variant, write only the shown structural keys; "
            "placement-dependent distinctions are selected in RELATION.",
        }

    def _relation_card(self, name):
        spec = self.library.relations[name]
        info = self.metadata["relations"][name]
        return {
            "id": name,
            "category": spec.category,
            "meaning": info["meaning"],
            "inputs": list(spec.params),
            "host_types": list(spec.host_types),
            "derives": list(spec.derives),
            "rules": deepcopy(info["rules"]),
            "write_format": _object_format(
                spec.params,
                [
                    key
                    for key, value in spec.params.items()
                    if value.get("required", True)
                ],
                numbers=True,
            ),
            "format_notes": _RELATION_NOTES,
        }

    def relation(self, op_ids):
        result = []
        used = set()
        for name in self._ids(op_ids):
            spec = self.library.ops[name]
            used.update(spec.placements)
            used.update(spec.extents)
            if "on_face" in spec.placements:
                used.add("coaxial")
            if spec.effect != "modify":
                used.add("mirror")
                if "on_face" in spec.placements or "on_surface" in spec.placements:
                    used.update(("pattern_linear", "pattern_polar"))
            ports = []
            for port, definition in spec.ports.items():
                item = {
                    "name": port,
                    "type": deepcopy(definition["type"]),
                    "role": definition["role"],
                    "meaning": self.metadata["ops"][name]["ports"][port],
                }
                condition = (
                    self.metadata["ops"][name].get("port_conditions", {}).get(port)
                )
                if condition:
                    item["when"] = condition
                ports.append(item)
            result.append(
                {
                    "id": name,
                    "placements": list(spec.placements),
                    "extents": list(spec.extents),
                    "ports": ports,
                    "derived": list(spec.derived),
                    "placement_notes": deepcopy(
                        self.metadata["ops"][name].get("placement_notes", [])
                    ),
                }
            )
        relations = [self._relation_card(name) for name in sorted(used)]
        for card in relations:
            del card[
                "format_notes"
            ]  # Shared once in a routed bundle; retained on a single read.
        return {
            "ops": result,
            "relations": relations,
            "format_notes": _RELATION_NOTES,
            "port_status": "Declared interfaces; physical ports must still survive in the current build.",
        }

    @staticmethod
    def _branches(schema, path):
        """Project nested variant inputs, without types or numeric domains."""
        result = {}
        if schema.get("type") == "array":
            return Cards._branches(schema["items"], path + "[]")
        for branch in schema.get("one_of", []):
            if branch.get("type") != "object":
                continue
            for name, child in branch.get("properties", {}).items():
                label = path + "." + name
                props = child.get("properties", {})
                required = child.get("required", [])
                result[label] = {
                    "required": [
                        key for key in required if "default" not in props[key]
                    ],
                    "optional": {
                        key: {"default": deepcopy(value["default"])}
                        for key, value in props.items()
                        if "default" in value
                    },
                }
                if child.get("type") not in ("object", "array"):
                    result[label]["value_required"] = True
                result.update(Cards._branches(child, label))
        return result

    def parameters(self, op_id):
        spec = self._op(op_id)
        conditional = deepcopy(
            self.metadata["ops"][op_id].get("conditional_inputs", {})
        )
        required, optional, branches = [], {}, {}
        for name, schema in spec.params.items():
            branches.update(self._branches(schema, name))
            if "default" in schema:
                optional[name] = {"default": deepcopy(schema["default"])}
            elif "default_from" in schema:
                optional[name] = {
                    "default_from": schema["default_from"],
                    "overridable": True,
                }
            elif name in conditional or not schema.get("required", True):
                conditional.setdefault(
                    name, "Required when active; no implicit default."
                )
            else:
                required.append(name)
        derived = {
            name: {"from": deepcopy(schema.get("from", []))}
            for name, schema in spec.derived.items()
        }
        for relation, field in spec.extents.items():
            if field in required:
                required.remove(field)
            conditional[field] = (
                "Required unless replaced by "
                + "/".join(r for r, f in spec.extents.items() if f == field)
                + "."
            )
            derived.setdefault(field, {"from": [], "instead_of_input": True})[
                "from"
            ].append(relation)
        projection = self.metadata["standard_defaults"].get(op_id, {})
        for path, default in projection.items():
            if "." not in path:
                if path in required:
                    required.remove(path)
                optional[path] = deepcopy(default)
            else:
                branch, field = path.rsplit(".", 1)
                if branch in branches:
                    if field in branches[branch]["required"]:
                        branches[branch]["required"].remove(field)
                    branches[branch]["optional"][field] = deepcopy(default)
        return {
            "id": op_id,
            "required": required,
            "optional": optional,
            "conditional": conditional,
            "derived": derived,
            "branches": branches,
        }

    def read(self, stage, what):
        """Read only the caller's current stage; no user-selected view/segment.

        `what`: catalog/index, op:<id> (or bare id), relation:<id>, or a dict
        with only `ops` for a batch. The environment owns `stage`.
        """
        if stage not in STAGES:
            raise LibraryError("cards.read.stage", "current stage", stage, STAGES)
        if isinstance(what, dict):
            if set(what) != {"ops"} or stage not in (
                "RECALL_FINE",
                "RELATION",
                "PARAM",
            ):
                raise LibraryError(
                    "cards.read.what", "current-stage operator request", what
                )
            names = self._ids(what["ops"])
            if stage == "RECALL_FINE":
                return self.recall(names)
            if stage == "RELATION":
                return self.relation(names)
            return [self.parameters(name) for name in names]
        if (
            not isinstance(what, str)
            or what.lower() == "all"
            or any(c in what for c in (" ", "/"))
        ):
            raise LibraryError(
                "cards.read.what",
                "current-stage card name; no cross-stage or all view",
                what,
            )
        if stage == "DESIGN" and what == "catalog":
            return self.design_catalog()
        if (
            stage in ("RECALL_COARSE", "RECALL_FINE", "RELATION", "PARAM")
            and what == "index"
        ):
            return self.index()
        if stage == "BUILD":
            raise LibraryError("cards.read.what", "no cards during BUILD", what, [])
        if what.startswith("relation:"):
            name = what.partition(":")[2]
            if stage != "RELATION" or name not in self.library.relations:
                raise LibraryError(
                    "cards.read.what",
                    "relation card only in RELATION",
                    what,
                    self.library.relations if stage == "RELATION" else [],
                )
            return self._relation_card(name)
        if stage in ("RECALL_FINE", "RELATION", "PARAM"):
            name = what.partition(":")[2] if what.startswith("op:") else what
            if stage == "RECALL_FINE":
                return self.recall([name])
            if stage == "RELATION":
                return self.relation([name])
            return self.parameters(name)
        raise LibraryError(
            "cards.read.what",
            "current-stage view",
            what,
            ["catalog"] if stage == "DESIGN" else ["index"],
        )
