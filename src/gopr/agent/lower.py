"""Pure, partial field lowering into the one authoritative oplib graph.

No geometry is inferred here.  Missing material-dependent values stay explicit;
the frozen graph parser receives only a complete ordinary JSON graph.
"""

from copy import deepcopy
from dataclasses import dataclass

from gopr.oplib.errors import LibraryError
from gopr.oplib.graph import Reference, parse
from gopr.oplib.spec import validate_value
from .provenance import ProvenanceError, resolve_value, verify_bounds
from .standards import coarse_pitch


MISSING = object()


@dataclass
class Prepared:
    pending: dict
    readonly: dict
    native_graph: dict
    provenance: dict
    path_map: dict


def _binding(value):
    return isinstance(value, dict) and bool(
        set(value) & {"ref", "field", "expr", "value", "source"}
    )


def _input_atom(atom, path):
    """Agent values may cite facts, derive explicitly, or make a reasoned choice."""
    if not isinstance(atom, dict):
        raise LibraryError(
            path,
            "a fact ref, explicit expression, or source-bearing chosen value",
            atom,
        )
    if set(atom) == {"ref"}:
        return
    if "expr" in atom:
        if set(atom) - {"expr", "source"} or atom.get("source", "derived") != "derived":
            raise LibraryError(path, "explicit derived expression", atom)
        expr = atom["expr"]
        if isinstance(expr, dict) and isinstance(expr.get("args"), list):
            for index, child in enumerate(expr["args"]):
                _input_atom(child, f"{path}.expr.args[{index}]")
        return  # Full expression shape and arithmetic are checked by provenance.
    if atom.get("source") != "chosen":
        raise LibraryError(
            path + ".source",
            "chosen, or a ref to verified DESIGN evidence",
            atom.get("source"),
            ["chosen", "ref", "expr"],
        )


def _unit(path, schema):
    if "unit" in schema:
        return schema["unit"]
    if ".relations." not in path:
        return None
    rel = path.split(".relations.", 1)[1].split(".", 1)[1]
    if any(
        rel.startswith(name)
        for name in (
            "on_face.at",
            "on_edge.at",
            "on_surface.station.distance",
            "pattern_linear.spacing",
            "pattern_polar.pcd",
        )
    ):
        return "mm"
    if rel in (
        "on_face.angle",
        "on_surface.angle",
        "pattern_polar.start_angle",
        "pattern_polar.span",
    ):
        return "degree"
    return None


class _Lower:
    strict_copy_source = (
        True  # Subclasses can delegate this check to offline evaluation.
    )

    def __init__(self, state, cards):
        self.state, self.cards = state, cards
        self.library = cards.library
        self.facts = state.facts()
        self.nodes = {node["id"]: node for node in state.nodes}
        self.design = {feature["id"]: feature for feature in state.design}
        self.dependencies = {nid: set() for nid in self.nodes}
        self.copy_refs = {
            feature["id"] + "." + item["id"]
            for feature in state.design
            for item in feature.get("copy", [])
        }
        self.copy_refs.update(
            feature["id"] + "." + item["id"]
            for feature in state.design
            for item in feature.get("dimensions", [])
            if item["name"] in ("count", "side_count", "tooth_count")
        )
        self.pending, self.provenance, self.path_map = {}, {}, {}
        self.auto, self.auto_used, self.used = {}, set(), set()
        self.bounds = {}
        self.inputs = dict(state.values)
        self.overrides = dict(state.overrides)
        overlap = set(self.inputs) & set(self.overrides)
        if overlap:
            raise LibraryError(
                "PARAM",
                "one channel per field",
                sorted(overlap),
                ["values", "override_defaults"],
            )
        self._bind_dimensions()

    def record(self, path, atom, owner="PARAM"):
        atom = deepcopy(atom)
        atom["owner"] = owner
        self.provenance[path] = atom
        return deepcopy(atom.get("value"))

    def missing(self, path, reason="Choose this missing size in PARAM.", **extra):
        if path in self.bounds:
            extra["stated_intervals"] = deepcopy(self.bounds[path])
        self.pending[path] = {
            "reason": reason,
            "range": {
                "status": "unknown",
                "reason": "No current host geometry is available to this pure lowerer.",
            },
            **extra,
        }
        return None

    def resolve(self, atom, path):
        _input_atom(atom, path)
        try:
            result = resolve_value(atom, self.facts, path, prompt=self.state.prompt)
        except ProvenanceError as error:
            raise LibraryError(
                error.path, error.expected, error.actual, error.options
            ) from None
        if result["source"] == "stated":
            evidence = result.get("provenance", result)
            for key in ("quote", "quote_start"):
                if key in evidence:
                    result[key] = evidence[key]
        return result

    def _bind_dimensions(self):
        for nid, node in self.nodes.items():
            mapping = self.cards.dimension_bindings(node["op"])
            for did in node["implements"]:
                if did not in self.design:
                    raise LibraryError(
                        f"RECALL_FINE.{nid}.implements",
                        "existing design feature",
                        did,
                        self.design,
                    )
                for dimension in self.design[did].get("dimensions", []):
                    role = dimension["name"], dimension.get("scope", "body")
                    ref = did + "." + dimension["id"]
                    interval = "min" in dimension or "max" in dimension
                    if interval:
                        checked = verify_bounds(
                            {
                                k: v
                                for k, v in dimension.items()
                                if k not in ("id", "name", "scope")
                            },
                            self.state.prompt,
                            ref,
                        )
                    for binding in mapping["native"]:
                        if role != (binding["name"], binding["scope"]):
                            continue
                        path = nid + ".params." + binding["path"]
                        if interval:
                            self.bounds.setdefault(path, []).append(
                                {"ref": ref, **checked}
                            )
                            continue
                        if path in self.auto:
                            raise LibraryError(
                                path,
                                "one unambiguous DESIGN dimension binding",
                                [self.auto[path]["ref"], ref],
                                [
                                    "revise dimension name/scope or implementation mapping"
                                ],
                            )
                        self.auto[path] = {"ref": ref}
                    for binding in mapping["design_only"]:
                        if role == (binding["name"], binding["scope"]):
                            if interval:
                                continue  # An interval cannot supply a fixed nominal/standard size.
                            path = nid + ".design." + binding["name"]
                            if path in self.provenance:
                                raise LibraryError(path, "one DESIGN nominal size", ref)
                            self.record(
                                path, self.resolve({"ref": ref}, path), "DESIGN"
                            )

    def _known_side(self, nid):
        """Only literal public convexity is evidence; no topology guessing."""
        for relation in self.state.relations.get(nid, {}).get("relations", []):
            if "on_surface" not in relation or not isinstance(
                relation["on_surface"], dict
            ):
                continue
            text = relation["on_surface"].get("face")
            if not isinstance(text, str):
                continue
            reference = Reference.parse(text, nid + ".on_surface.face")
            if reference.node not in self.nodes:
                continue
            host = self.library.ops[self.nodes[reference.node]["op"]]
            port = host.port(reference.port)
            convex = port.get("geometry", {}).get("convex")
            if isinstance(convex, bool):
                return "external" if convex else "internal"
        return None

    def _has_value(self, path, raw=MISSING):
        return (
            path in self.auto
            or path in self.inputs
            or path in self.overrides
            or raw is not MISSING
            and raw is not None
            and raw != {}
        )

    def _derived(self, path, origin, reason):
        if path in self.inputs or path in self.overrides or path in self.auto:
            raise LibraryError(
                path,
                "read-only relation-derived field; omit explicit input",
                None,
                ["revise RELATION or DESIGN"],
            )
        self.record(
            path,
            {
                "source": "derived",
                "origin": origin,
                "status": "unresolved",
                "reason": reason,
            },
            "RELATION",
        )
        self.path_map["features." + path] = path

    def _reference(self, value, schema, path):
        reference = Reference.parse(value, path)
        if reference.node not in self.nodes:
            raise LibraryError(path, "existing feature reference", value, self.nodes)
        owner = path.split(".", 1)[0]
        if reference.node == owner:
            raise LibraryError(
                path,
                "another feature, not a self reference",
                value,
                [nid for nid in self.nodes if nid != owner],
            )
        self.dependencies[owner].add(reference.node)
        port = self.library.ops[self.nodes[reference.node]["op"]].port(
            reference.port, path
        )
        types = port["type"] if isinstance(port["type"], list) else [port["type"]]
        allowed, roles = schema.get("port_types", []), schema.get("port_roles", [])
        if allowed and not set(types) & set(allowed):
            raise LibraryError(path, "compatible declared port type", types, allowed)
        if roles and port["role"] not in roles:
            raise LibraryError(path, "compatible port role", port["role"], roles)

    def _numeric(self, schema, raw, path, native, origin, owner, default_origin=None):
        self.path_map[native] = path
        base = None
        if path in self.auto:
            self.auto_used.add(path)
            base = self.resolve(self.auto[path], path)
        if _binding(raw):
            if "field" in raw:
                if set(raw) != {"field"} or raw["field"] != path:
                    raise LibraryError(
                        path, "placeholder for this exact field", raw, [path]
                    )
            else:
                if owner != "RELATION":
                    raise LibraryError(
                        path,
                        "numeric facts and expressions belong in PARAM, not the variant skeleton",
                        raw,
                    )
                if base is not None:
                    raise LibraryError(path, "one numeric evidence binding", raw)
                base = self.resolve(raw, path)
        elif raw is not MISSING and raw is not None and raw != {}:
            if default_origin is None:
                raise LibraryError(
                    path,
                    "numeric value via PARAM source atom or relation fact/field binding",
                    raw,
                )
            base = {
                "value": deepcopy(raw),
                "source": "default",
                "origin": default_origin,
            }
        if base is None and "default" in schema:
            base = {
                "value": deepcopy(schema["default"]),
                "source": "default",
                "origin": origin + ".default",
            }
        # Agent-layer standard default projection, without changing the native schema.
        if base is None and ".params." in path:
            nid, parameter = path.split(".params.", 1)
            projected = (
                self.cards.metadata["standard_defaults"]
                .get(self.nodes[nid]["op"], {})
                .get(parameter, {})
            )
            if "default" in projected:
                base = {
                    "value": projected["default"],
                    "source": "default",
                    "origin": f"gopr/agent/public/cards.json#standard_defaults/{self.nodes[nid]['op']}/{parameter}",
                }
            elif self.nodes[nid]["op"] == "thread" and parameter == "pitch":
                base = coarse_pitch(
                    self.provenance.get(nid + ".design.nominal_diameter")
                )
        if (
            base is not None
            and base["source"] in ("stated", "derived")
            and (path in self.inputs or path in self.overrides)
        ):
            raise LibraryError(
                path,
                "read-only " + base["source"] + "; revise its originating fact or rule",
                None,
            )
        if path in self.inputs:
            self.used.add(path)
            if base is not None and base["source"] == "default":
                raise LibraryError(
                    path, "use override_defaults for a default value", self.inputs[path]
                )
            base = self.resolve(self.inputs[path], path)
        if path in self.overrides:
            self.used.add(path)
            if base is None or base["source"] != "default":
                raise LibraryError(
                    path, "an existing default to override", self.overrides[path]
                )
            replacement = self.overrides[path]
            if (
                not isinstance(replacement, dict)
                or replacement.get("source") != "chosen"
            ):
                raise LibraryError(
                    path, "chosen value and reason for a default override", replacement
                )
            base = self.resolve(replacement, path)
        if base is None:
            why = "Choose this missing size in PARAM."
            if self.strict_copy_source and (
                ".pattern_linear.count" in path or ".pattern_polar.count" in path
            ):
                return self.missing(
                    path,
                    "Choose the structural copy count in DESIGN, then cite that count fact.",
                    owner="DESIGN",
                    requires="ref",
                )
            if (
                path.endswith(".params.pitch")
                and self.nodes[path.split(".", 1)[0]]["op"] == "thread"
            ):
                why = "Coarse pitch needs an explicit DESIGN nominal diameter matching a public ISO 261 row; otherwise supply pitch explicitly. Never infer nominal size from an internal minor diameter."
            return self.missing(path, why)
        if self.strict_copy_source and (
            ".pattern_linear.count" in path or ".pattern_polar.count" in path
        ):
            if base.get("ref") not in self.copy_refs:
                raise LibraryError(
                    path,
                    "ref to a structural copy/count fact from DESIGN; do not choose copy count in PARAM",
                    base,
                    sorted(self.copy_refs),
                )
        expected_unit = _unit(path, schema)
        if base.get("unit") is not None and base["unit"] != expected_unit:
            raise LibraryError(
                path + ".unit", expected_unit or "dimensionless value", base["unit"]
            )
        if expected_unit is not None and "unit" not in base:
            base["unit"] = expected_unit
            base["unit_origin"] = "field unit under the global mm/degree convention"
        value = validate_value(base["value"], schema, path)
        for bound in self.bounds.get(path, []):
            if bound.get("unit") is not None and bound["unit"] != expected_unit:
                raise LibraryError(
                    path + ".unit",
                    "same quantity kind as original interval",
                    bound["unit"],
                )
            if ("min" in bound and value < bound["min"]) or (
                "max" in bound and value > bound["max"]
            ):
                raise LibraryError(
                    path,
                    "value inside the original DESIGN interval",
                    value,
                    [
                        {
                            k: v
                            for k, v in bound.items()
                            if k in ("ref", "min", "max", "quote")
                        }
                    ],
                )
        if path in self.bounds:
            base["stated_intervals"] = deepcopy(self.bounds[path])
        owner = (
            "DESIGN"
            if "ref" in base and self.facts[base["ref"]].get("source") == "chosen"
            else "PARAM"
        )
        self.record(path, base, owner)
        return value

    def walk(self, schema, raw, path, native, origin, owner, default_origin=None):
        self.path_map[native] = path
        if raw is MISSING and "default" in schema:
            raw, default_origin = deepcopy(schema["default"]), origin + ".default"
        if "one_of" in schema:
            branches = schema["one_of"]
            if (
                _binding(raw)
                or path in self.inputs
                or path in self.overrides
                or path in self.auto
            ):
                numeric = [
                    item
                    for item in branches
                    if item.get("type") in ("number", "integer")
                ]
                if len(numeric) == 1:
                    return self._numeric(
                        numeric[0], raw, path, native, origin, owner, default_origin
                    )
            if raw is MISSING:
                if any(b.get("type") in ("number", "integer") for b in branches):
                    return self.missing(
                        path,
                        "Supply a numeric value in PARAM, or select an array skeleton in RELATION.",
                    )
                raise LibraryError(
                    path,
                    "select one variant branch in " + owner,
                    None,
                    [
                        list(b.get("properties", {})) or b.get("enum", [])
                        for b in branches
                    ],
                )
            matches = []
            for index, branch in enumerate(branches):
                typ = branch.get("type")
                if (
                    typ == "object"
                    and isinstance(raw, dict)
                    and raw
                    and set(raw) <= set(branch.get("properties", {}))
                ):
                    matches.append((index, branch))
                elif typ == "array" and isinstance(raw, list):
                    matches.append((index, branch))
                elif (
                    typ in ("string", "reference")
                    and isinstance(raw, str)
                    and ("enum" not in branch or raw in branch["enum"])
                ):
                    matches.append((index, branch))
                elif typ in ("number", "integer") and (
                    raw is None
                    or isinstance(raw, (int, float))
                    and not isinstance(raw, bool)
                ):
                    matches.append((index, branch))
            if len(matches) != 1:
                raise LibraryError(
                    path,
                    "one explicit schema branch in " + owner,
                    raw,
                    [
                        list(b.get("properties", {})) or b.get("enum", [b.get("type")])
                        for b in branches
                    ],
                )
            index, branch = matches[0]
            return self.walk(
                branch,
                raw,
                path,
                native,
                origin + f".one_of[{index}]",
                owner,
                default_origin,
            )
        typ = schema.get("type")
        if typ in ("number", "integer"):
            return self._numeric(
                schema, raw, path, native, origin, owner, default_origin
            )
        if path in self.inputs or path in self.overrides:
            raise LibraryError(
                path,
                "PARAM writes numeric leaves only; revise structure in " + owner,
                None,
            )
        if typ == "object":
            if raw is MISSING:
                raw = {}
            if not isinstance(raw, dict) or _binding(raw):
                raise LibraryError(path, "object skeleton in " + owner, raw)
            props = schema.get("properties", {})
            unknown = set(raw) - set(props)
            if unknown:
                raise LibraryError(
                    path + "." + sorted(unknown)[0],
                    "declared field",
                    raw[sorted(unknown)[0]],
                    props,
                )
            result = {}
            for name, child in props.items():
                child_path = path + "." + name
                child_raw = raw.get(name, MISSING)
                active = (
                    name in schema.get("required", [])
                    or "default" in child
                    or child_path in self.auto
                    or child_path in self.inputs
                    or child_path in self.overrides
                    or child_raw is not MISSING
                )
                if active:
                    child_origin = (
                        origin
                        + ("." if origin.endswith("#params") else ".properties.")
                        + name
                    )
                    result[name] = self.walk(
                        child,
                        child_raw,
                        child_path,
                        native + "." + name,
                        child_origin,
                        owner,
                        default_origin + "." + name if default_origin else None,
                    )
            return result
        if typ == "array":
            if raw is MISSING:
                if "length" not in schema:
                    raise LibraryError(
                        path, "explicit array skeleton in " + owner, None
                    )
                raw = [None] * schema["length"]
            if not isinstance(raw, list):
                raise LibraryError(path, "array skeleton", raw)
            if "length" in schema and len(raw) != schema["length"]:
                raise LibraryError(path, f"array length {schema['length']}", len(raw))
            for name, valid in (
                ("min_items", lambda n, x: n >= x),
                ("max_items", lambda n, x: n <= x),
            ):
                if name in schema and not valid(len(raw), schema[name]):
                    raise LibraryError(path, f"{name} {schema[name]}", len(raw))
            return [
                self.walk(
                    schema["items"],
                    item,
                    path + f".{i}",
                    native + f"[{i}]",
                    origin + ".items",
                    owner,
                    default_origin + f"[{i}]" if default_origin else None,
                )
                for i, item in enumerate(raw)
            ]
        if raw is MISSING or raw is None:
            raise LibraryError(
                path,
                "explicit structural choice in " + owner,
                None,
                schema.get("enum", []),
            )
        if _binding(raw):
            raise LibraryError(
                path, "a structural value, not a numeric provenance atom", raw
            )
        value = validate_value(raw, schema, path)
        if typ == "reference":
            self._reference(value, schema, path)
        atom = (
            {"value": value, "source": "default", "origin": default_origin}
            if default_origin
            else {
                "value": value,
                "source": "chosen",
                "reason": "Explicit " + owner + " structural decision.",
            }
        )
        self.record(path, atom, owner)
        return value

    def run(self):
        graph = {"part": self.state.part, "features": {}}
        bases = []
        for node in self.state.nodes:
            nid, op = node["id"], node["op"]
            spec = self.library.ops[op]
            variant = node.get("variant", {})
            if not isinstance(variant, dict) or set(variant) - set(spec.params):
                raise LibraryError(
                    f"{nid}.variant",
                    "native discrete variant fields",
                    variant,
                    spec.params,
                )
            entry = self.state.relations.get(nid, {"relations": []})
            relations = entry["relations"]
            declared_names = {
                next(iter(item))
                for item in relations
                if isinstance(item, dict) and len(item) == 1
            }
            categories = {}
            for index, item in enumerate(relations):
                path = f"{nid}.relations.{index}"
                if not isinstance(item, dict) or len(item) != 1:
                    raise LibraryError(
                        path, "one relation per mapping", item, self.library.relations
                    )
                name = next(iter(item))
                if name not in self.library.relations:
                    raise LibraryError(
                        path, "registered relation", name, self.library.relations
                    )
                relation = self.library.relations[name]
                category = (
                    relation.replication_mode
                    if relation.category == "replication"
                    else relation.category
                )
                categories[category] = categories.get(category, 0) + 1
            for category in (
                "placement",
                "extent",
                "pattern",
                "mirror",
                "target",
                "constraint",
            ):
                if categories.get(category, 0) > 1:
                    raise LibraryError(
                        nid + ".relations",
                        "at most one " + category + " relation",
                        categories[category],
                    )
            if nid in self.state.relations:
                if spec.effect == "modify":
                    if categories.get("target") != 1 or declared_names != {"edges"}:
                        raise LibraryError(
                            nid + ".relations",
                            "one edges target for a modifier; select host instances explicitly",
                            relations,
                            ["edges"],
                        )
                elif categories.get("target", 0):
                    raise LibraryError(
                        nid + ".relations",
                        "placement, not an edge target",
                        relations,
                        spec.placements,
                    )
                elif not categories.get("placement", 0):
                    if spec.effect != "add":
                        raise LibraryError(
                            nid + ".relations",
                            "exactly one placement for a cutting feature",
                            relations,
                            spec.placements,
                        )
                    bases.append(nid)
            lowered_relations, extent_fields, names = [], {}, []
            for index, item in enumerate(relations):
                path = f"{nid}.relations.{index}"
                if not isinstance(item, dict) or len(item) != 1:
                    raise LibraryError(
                        path, "one relation per mapping", item, self.library.relations
                    )
                name = next(iter(item))
                if name not in self.library.relations:
                    raise LibraryError(
                        path, "registered relation", name, self.library.relations
                    )
                names.append(name)
                rel = self.library.relations[name]
                if (
                    rel.category in ("placement", "target")
                    and name not in spec.placements
                ):
                    raise LibraryError(
                        path, "accepted connection", name, spec.placements
                    )
                if rel.category == "extent":
                    if name not in spec.extents:
                        raise LibraryError(path, "supported extent", name, spec.extents)
                    extent_fields[spec.extents[name]] = path + "." + name
                raw = item[name]
                if rel.shorthand and not isinstance(raw, dict):
                    raw = {rel.shorthand: raw}
                schema = {
                    "type": "object",
                    "properties": rel.params,
                    "required": [
                        k
                        for k, s in rel.params.items()
                        if s.get("required", True) and "default" not in s
                    ],
                }
                if name == "pattern_polar":
                    if "on_face" in declared_names:
                        schema["required"].append("pcd")
                    elif "on_surface" in declared_names and (
                        isinstance(raw, dict)
                        and "pcd" in raw
                        or path + ".pattern_polar.pcd" in self.inputs
                    ):
                        raise LibraryError(
                            path + ".pattern_polar.pcd",
                            "omit pitch circle on a surface host",
                            None,
                        )
                if name == "pattern_linear" and isinstance(raw, dict):
                    grid = isinstance(raw.get("count"), list)
                    if grid:
                        if "on_face" not in declared_names or "direction" in raw:
                            raise LibraryError(
                                path + ".pattern_linear.direction",
                                "plane grid without direction override",
                                raw.get("direction"),
                            )
                        raw = deepcopy(raw)
                        raw.setdefault("spacing", [None, None])
                        if not isinstance(raw["spacing"], list):
                            raise LibraryError(
                                path + ".pattern_linear.spacing",
                                "two spacings for a two-dimensional grid",
                                raw["spacing"],
                            )
                    elif "on_face" in declared_names:
                        schema["required"].append("direction")
                value = self.walk(
                    schema,
                    raw,
                    path + "." + name,
                    f"features.{nid}.relations[{index}].{name}",
                    f"gopr/oplib/relations/{name}/spec.yaml#params",
                    "RELATION",
                )
                lowered_relations.append({name: value})
            if nid not in self.state.relations:
                self.pending[nid + ".relations"] = {
                    "reason": "Choose placement/target or an explicit base entry in RELATION.",
                    "owner": "RELATION",
                }
            params = {}
            for name, schema in spec.derived.items():
                self._derived(
                    nid + ".params." + name,
                    f"gopr/oplib/ops/{op}/spec.yaml#derived.{name}",
                    "Computed by the real host/extent resolver; never a native graph input.",
                )
            side = self._known_side(nid) if op == "spline" else None
            if (
                op == "spline"
                and not side
                and all(
                    self._has_value(nid + ".params." + key, variant.get(key, MISSING))
                    for key in ("d", "D")
                )
            ):
                raise LibraryError(
                    nid + ".params",
                    "one intrinsic spline diameter; the other comes from the host",
                    ["d", "D"],
                )
            for name, schema in spec.params.items():
                path = nid + ".params." + name
                native = "features." + path
                origin = f"gopr/oplib/ops/{op}/spec.yaml#params.{name}"
                raw = variant.get(name, MISSING)
                if name in extent_fields:
                    if raw is not MISSING and raw is not None and raw != {}:
                        raise LibraryError(
                            path, "extent or explicit size, not both", raw
                        )
                    self._derived(
                        path,
                        extent_fields[name],
                        "Extent is resolved from current material/target geometry.",
                    )
                    continue
                required = schema.get("required", True)
                forbidden = False
                if op == "slot" and name == "length":
                    ends = variant.get("ends", {})
                    required = ends.get("start") == ends.get("end") == "round"
                    forbidden = "open" in ends.values()
                elif op == "groove" and name == "middle_d":
                    required, forbidden = "on_face" in names, "on_surface" in names
                elif op == "spline" and name in ("d", "D"):
                    if side:
                        required = name == ("d" if side == "external" else "D")
                        forbidden = not required
                    else:
                        other = "D" if name == "d" else "d"
                        required = not self._has_value(
                            nid + ".params." + other, variant.get(other, MISSING)
                        )
                if forbidden:
                    if self._has_value(path, raw):
                        raise LibraryError(
                            path, "omitted for this selected placement/variant", None
                        )
                    continue
                if (
                    "default_from" in schema
                    and path not in self.auto
                    and path not in self.overrides
                ):
                    if self._has_value(path, raw):
                        raise LibraryError(
                            path,
                            "override_defaults to replace the whole-edge default",
                            None,
                        )
                    self.record(
                        path,
                        {
                            "source": "default",
                            "origin": origin + ".default_from",
                            "rule": schema["default_from"],
                            "status": "unresolved",
                        },
                    )
                    self.path_map[native] = path
                    continue
                if "default_from" in schema and path in self.overrides:
                    if path in self.auto:
                        raise LibraryError(
                            path,
                            "read-only stated field; revise DESIGN",
                            self.overrides[path],
                        )
                    replacement = self.overrides[path]
                    if (
                        not isinstance(replacement, dict)
                        or replacement.get("source") != "chosen"
                    ):
                        raise LibraryError(
                            path,
                            "chosen value and reason for a default override",
                            replacement,
                        )
                    atom = self.resolve(replacement, path)
                    if atom.get("unit") not in (None, _unit(path, schema)):
                        raise LibraryError(
                            path + ".unit", _unit(path, schema), atom["unit"]
                        )
                    if "unit" not in atom and _unit(path, schema) is not None:
                        atom["unit"] = _unit(path, schema)
                        atom["unit_origin"] = (
                            "field unit under the global mm/degree convention"
                        )
                    params[name] = validate_value(atom["value"], schema, path)
                    self.record(path, atom)
                    self.used.add(path)
                    self.path_map[native] = path
                    continue
                if required or "default" in schema or self._has_value(path, raw):
                    params[name] = self.walk(
                        schema, raw, path, native, origin, "RECALL_FINE"
                    )
            graph["features"][nid] = {
                "op": op,
                "params": params,
                "relations": lowered_relations,
            }
        if self.nodes and set(self.state.relations) == set(self.nodes):
            if len(bases) != 1:
                raise LibraryError(
                    "RELATION.nodes",
                    "exactly one additive base without placement",
                    bases,
                )
            waiting, ordered = list(self.nodes), set()
            while waiting:
                ready = next(
                    (nid for nid in waiting if self.dependencies[nid] <= ordered), None
                )
                if ready is None:
                    raise LibraryError(
                        "RELATION.dependencies", "acyclic feature references", waiting
                    )
                waiting.remove(ready)
                ordered.add(ready)
        unused = (set(self.inputs) | set(self.overrides)) - self.used
        if unused:
            path = sorted(unused)[0]
            raise LibraryError(
                path,
                "an active exact numeric field ID",
                None,
                sorted(set(self.pending) | set(self.provenance)),
            )
        unbound = set(self.auto) - self.auto_used
        if unbound:
            path = sorted(unbound)[0]
            raise LibraryError(
                path,
                "DESIGN dimension targets an active selected branch; revise RECALL_FINE or its scope",
                self.auto[path],
            )
        readonly = {
            p: deepcopy(a)
            for p, a in self.provenance.items()
            if a["source"] in ("stated", "derived", "default") or a["owner"] != "PARAM"
        }
        return Prepared(self.pending, readonly, graph, self.provenance, self.path_map)


def prepare(state, cards, *, previous=None, written_fields=None):
    """Return a fresh partial projection. No parse, CAD, mutation or R7 sorting.

    Pass previous plus this request's exact written fields to reject identical
    rewrites as well as changed values of earlier explicit refs/expressions.
    An environment may instead check its prior readonly view before writing.
    """
    if previous is not None:
        before = prepare(previous, cards)
        written = (
            set(written_fields)
            if written_fields is not None
            else {
                key
                for channel in ("values", "overrides")
                for key, value in getattr(state, channel).items()
                if value != getattr(previous, channel).get(key, MISSING)
            }
        )
        for path in written:
            atom = before.readonly.get(path)
            if atom and (
                atom["source"] in ("stated", "derived") or atom["owner"] != "PARAM"
            ):
                raise LibraryError(
                    path,
                    "read-only field; revise its originating stage",
                    atom["source"],
                )
    return _Lower(state, cards).run()


def compile_graph(state, cards):
    """Parse only when complete; the frozen parser is the final authority."""
    result = prepare(state, cards)
    if result.pending:
        first = next(iter(result.pending))
        raise LibraryError(
            first, "complete required fields before BUILD", None, result.pending
        )
    return parse(result.native_graph, cards.library)
