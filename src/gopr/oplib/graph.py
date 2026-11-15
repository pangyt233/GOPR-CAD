"""Part graph parsing and deterministic dependency ordering, no CAD execution."""

from dataclasses import dataclass
import json
import re
from .errors import LibraryError
from .spec import keys, mapping, validate_parameters

REFERENCE = re.compile(
    r"^(?P<node>[A-Za-z][A-Za-z0-9_]*)(?:\[(?P<instance>\d+)\])?\.(?P<port>[A-Za-z][A-Za-z0-9_]*)$"
)


@dataclass(frozen=True)
class Reference:
    node: str
    port: str
    instance: int | None = None

    @classmethod
    def parse(cls, text, path):
        match = REFERENCE.fullmatch(text) if isinstance(text, str) else None
        if not match:
            raise LibraryError(
                path, "Feature[optional index].port", text, ["F1.top", "F1[0].top"]
            )
        return cls(
            match["node"],
            match["port"],
            int(match["instance"]) if match["instance"] is not None else None,
        )


def references(value, schema, path):
    """Only declared reference fields participate in graph dependencies."""
    if "one_of" in schema:
        from .spec import validate_value

        for branch in schema["one_of"]:
            try:
                validate_value(value, branch, path)
            except LibraryError:
                continue
            yield from references(value, branch, path)
            return
    elif schema["type"] == "reference":
        yield (
            path,
            Reference.parse(value, path),
            tuple(schema.get("port_types", ())),
            tuple(schema.get("port_roles", ())),
        )
    elif schema["type"] == "object":
        for key, child in schema.get("properties", {}).items():
            if key in value:
                yield from references(value[key], child, path + "." + key)
    elif schema["type"] == "array":
        for i, item in enumerate(value):
            yield from references(item, schema["items"], f"{path}[{i}]")


@dataclass(frozen=True)
class Feature:
    id: str
    op: str
    params: dict
    relations: tuple
    dependencies: tuple

    def data(self):
        return {"op": self.op, "params": self.params, "relations": list(self.relations)}


@dataclass(frozen=True)
class PartGraph:
    part: str
    features: dict
    order: tuple

    def data(self):
        return {
            "part": self.part,
            "features": {name: f.data() for name, f in self.features.items()},
        }

    def canonical_json(self):
        # Feature order is material-operation order among unrelated nodes;
        # sorting these keys could change the part's meaning.
        return json.dumps(
            self.data(), ensure_ascii=False, allow_nan=False, separators=(",", ":")
        )


def parse(data, library):
    keys(data, ("part", "features"), ("features",), "graph")
    part = data.get("part", "")
    if not isinstance(part, str):
        raise LibraryError("graph.part", "string", part)
    raw = mapping(data["features"], "graph.features")
    if not raw:
        raise LibraryError("graph.features", "at least one feature", raw)
    for fid, item in raw.items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", fid):
            raise LibraryError("graph.features." + fid, "feature identifier", fid)
        keys(item, ("op", "params", "relations"), ("op",), "features." + fid)
        if not isinstance(item["op"], str) or item["op"] not in library.ops:
            raise LibraryError(
                f"features.{fid}.op", "registered operator", item["op"], library.ops
            )
    features = {}
    bases = []
    for fid, item in raw.items():
        path = "features." + fid
        op = library.ops[item["op"]]
        relation_data = item.get("relations", [])
        if not isinstance(relation_data, list):
            raise LibraryError(
                path + ".relations", "list of relation mappings", relation_data
            )
        normalized = []
        categories = {}
        dependencies = []
        ref_fields = []
        extent_params = set()
        for i, rel in enumerate(relation_data):
            rpath = f"{path}.relations[{i}]"
            if not isinstance(rel, dict) or len(rel) != 1:
                raise LibraryError(
                    rpath, "one relation per mapping", rel, library.relations
                )
            name = next(iter(rel))
            if name not in library.relations:
                raise LibraryError(
                    rpath, "registered relation", name, library.relations
                )
            spec = library.relations[name]
            category = spec.category
            if category in ("placement", "target") and name not in op.placements:
                raise LibraryError(rpath, "accepted connection", name, op.placements)
            normalized_params = spec.normalize(rel[name], rpath + "." + name)
            normalized.append({name: normalized_params})
            key = spec.replication_mode if category == "replication" else category
            categories[key] = categories.get(key, 0) + 1
            if category == "extent":
                if name in op.extents:
                    extent_params.add(op.extents[name])
                else:
                    raise LibraryError(
                        rpath,
                        "extent supported by this operation",
                        name,
                        list(op.extents),
                    )
            for key, value in normalized_params.items():
                for field, ref, allowed, roles in references(
                    value, spec.params[key], rpath + "." + name + "." + key
                ):
                    ref_fields.append((field, ref, allowed or spec.host_types, roles))
                    if ref.node not in dependencies:
                        dependencies.append(ref.node)
        for category in ("placement", "extent", "pattern", "mirror", "target"):
            if categories.get(category, 0) > 1:
                raise LibraryError(
                    path + ".relations",
                    f"at most one {category} relation",
                    categories[category],
                )
        if op.effect == "modify":
            if (
                categories.get("target") != 1
                or categories.get("placement", 0)
                or categories.get("extent", 0)
            ):
                raise LibraryError(
                    path + ".relations",
                    "one target relation; no placement or extent",
                    relation_data,
                    op.placements,
                )
        else:
            if categories.get("target", 0):
                raise LibraryError(
                    path + ".relations",
                    "placement, not edge target",
                    relation_data,
                    op.placements,
                )
            if not categories.get("placement", 0):
                if op.effect != "add":
                    raise LibraryError(
                        path + ".relations",
                        "exactly one placement",
                        relation_data,
                        op.placements,
                    )
                bases.append(fid)
        given = item.get("params", {})
        mapping(given, path + ".params")
        conflicts = set(given) & extent_params
        if conflicts:
            raise LibraryError(
                path + ".params",
                "either explicit size or extent relation, not both",
                sorted(conflicts),
            )
        supplied_by_relations = extent_params | set(op.derived)
        params = validate_parameters(
            given, op.params, path + ".params", supplied_by_relations
        )
        for field, ref, allowed, roles in ref_fields:
            if ref.node == fid:
                raise LibraryError(
                    field,
                    "another feature, not self",
                    ref.node,
                    [n for n in raw if n != fid],
                )
            if ref.node not in raw:
                raise LibraryError(field, "existing feature", ref.node, raw)
            port = library.ops[raw[ref.node]["op"]].port(ref.port, field)
            if roles and port["role"] not in roles:
                raise LibraryError(
                    field, "compatible port evidence role", port["role"], roles
                )
            typ = port["type"]
            types = (typ,) if isinstance(typ, str) else tuple(typ)
            # Variant ports are admitted provisionally; the resolver checks the actual geometry kind.
            if allowed and not set(types).intersection(allowed):
                raise LibraryError(field, "compatible host port type", types, allowed)
        features[fid] = Feature(
            fid, op.id, params, tuple(normalized), tuple(dependencies)
        )
    if len(bases) != 1:
        raise LibraryError(
            "graph.features", "exactly one additive base without placement", bases
        )
    pending = list(features)
    ordered = []
    while pending:
        ready = next(
            (
                name
                for name in pending
                if set(features[name].dependencies) <= set(ordered)
            ),
            None,
        )
        if ready is None:
            raise LibraryError(
                "graph.dependencies", "acyclic feature references", pending
            )
        pending.remove(ready)
        ordered.append(ready)
    return PartGraph(part, features, tuple(ordered))
