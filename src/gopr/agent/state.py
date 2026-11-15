"""Editable engineering decisions, before lowering to the single oplib Graph."""

from copy import deepcopy
from dataclasses import dataclass, field
import re

from gopr.oplib.errors import LibraryError
from gopr.oplib.spec import keys, mapping
from .provenance import verify_stated, verify_bounds, verify_constraint_text

STAGES = ("DESIGN", "RECALL_COARSE", "RECALL_FINE", "RELATION", "PARAM", "BUILD")
ID = re.compile(r"[A-Za-z][A-Za-z0-9_]*\Z")
QUALITATIVE = ("attachment", "position", "extent", "copy")


def identifier(value, path):
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise LibraryError(
            path, "identifier: letter followed by letters/digits/underscore", value
        )
    return value


def text(value, path):
    if not isinstance(value, str) or not value.strip():
        raise LibraryError(path, "nonempty text", value)
    return value


def quoted(item, prompt, path):
    quote = text(item.get("quote"), path + ".quote")
    if quote not in prompt:
        raise LibraryError(
            path + ".quote", "literal original requirement excerpt", quote
        )
    return quote


def design_features(payload, prompt, dimension_names):
    keys(payload, ("features",), ("features",), "DESIGN")
    if not isinstance(payload["features"], list) or not payload["features"]:
        raise LibraryError(
            "DESIGN.features", "nonempty feature list", payload["features"]
        )
    seen = set()
    result = []
    for index, raw in enumerate(payload["features"]):
        path = f"DESIGN.features[{index}]"
        keys(
            raw,
            (
                "id",
                "term",
                "shape",
                "existence",
                "dimensions",
                "constraints",
                *QUALITATIVE,
            ),
            ("id", "term", "shape", "existence"),
            path,
        )
        fid = identifier(raw["id"], path + ".id")
        if fid in seen:
            raise LibraryError(path + ".id", "unique design feature", fid)
        seen.add(fid)
        feature = deepcopy(raw)
        text(feature["term"], path + ".term")
        text(feature["shape"], path + ".shape")
        existence = feature["existence"]
        keys(existence, ("source", "quote", "reason"), ("source",), path + ".existence")
        if existence["source"] == "stated":
            quoted(existence, prompt, path + ".existence")
        elif existence["source"] == "chosen":
            text(existence.get("reason"), path + ".existence.reason")
        else:
            raise LibraryError(
                path + ".existence.source",
                "structural decision source",
                existence["source"],
                ["stated", "chosen"],
            )
        facts_seen = set()
        for group in ("dimensions", *QUALITATIVE):
            items = feature.setdefault(group, [])
            if not isinstance(items, list):
                raise LibraryError(path + "." + group, "list", items)
            for j, item in enumerate(items):
                p = f"{path}.{group}[{j}]"
                if group == "dimensions":
                    interval = "min" in item or "max" in item
                    numeric = (
                        tuple(key for key in ("min", "max") if key in item)
                        if interval
                        else ("value",)
                    )
                    keys(
                        item,
                        (
                            "id",
                            "name",
                            "scope",
                            *numeric,
                            "quote",
                            "unit",
                            "quote_start",
                            "source",
                        ),
                        ("id", "name", *numeric, "quote"),
                        p,
                    )
                    if item.get("source", "stated") != "stated":
                        raise LibraryError(
                            p + ".source",
                            "stated dimensions in DESIGN; choose missing sizes in PARAM",
                            item.get("source"),
                        )
                    if item["name"] not in dimension_names:
                        raise LibraryError(
                            p + ".name",
                            "engineering dimension name",
                            item["name"],
                            dimension_names,
                        )
                    verify = verify_bounds if interval else verify_stated
                    atom = verify(
                        {
                            k: v
                            for k, v in item.items()
                            if k not in ("id", "name", "scope")
                        },
                        prompt,
                        p,
                    )
                    item.update(atom)
                    item.setdefault("scope", "body")
                    text(item["scope"], p + ".scope")
                else:
                    keys(
                        item,
                        (
                            "id",
                            "value",
                            "quote",
                            "source",
                            "reason",
                            "unit",
                            "quote_start",
                        ),
                        ("id", "value"),
                        p,
                    )
                    source = item.get("source", "stated")
                    if source == "stated":
                        quoted(item, prompt, p)
                        if isinstance(item["value"], (int, float)) and not isinstance(
                            item["value"], bool
                        ):
                            item.update(
                                verify_stated(
                                    {k: v for k, v in item.items() if k != "id"},
                                    prompt,
                                    p,
                                )
                            )
                        elif not isinstance(item["value"], (str, bool)):
                            raise LibraryError(
                                p + ".value",
                                "qualitative text, boolean or explicit count",
                                item["value"],
                            )
                    elif source == "chosen" and group == "copy":
                        # Structural count choices belong in DESIGN; dimensions do not.
                        text(item.get("reason"), p + ".reason")
                    else:
                        raise LibraryError(
                            p + ".source",
                            "quoted design fact; chosen only for structural copy",
                            source,
                            ["stated", "chosen (copy)"],
                        )
                    item["source"] = source
                name = identifier(item["id"], p + ".id")
                if name in facts_seen:
                    raise LibraryError(
                        p + ".id", "unique fact ID inside this feature", name
                    )
                facts_seen.add(name)
        constraints = feature.setdefault("constraints", [])
        if not isinstance(constraints, list):
            raise LibraryError(
                path + ".constraints",
                "list of quoted deferred constraints",
                constraints,
            )
        for j, item in enumerate(constraints):
            p = f"{path}.constraints[{j}]"
            keys(
                item,
                ("id", "text", "quote", "quote_start", "target_stage"),
                ("id", "text", "quote", "target_stage"),
                p,
            )
            name = identifier(item["id"], p + ".id")
            if name in facts_seen:
                raise LibraryError(
                    p + ".id", "unique fact/constraint ID inside this feature", name
                )
            facts_seen.add(name)
            text(item["text"], p + ".text")
            item["quote_start"] = verify_constraint_text(item, prompt, p)
            if item["target_stage"] not in ("PARAM", "RELATION"):
                raise LibraryError(
                    p + ".target_stage",
                    "PARAM or RELATION; defer interpretation and calculation",
                    item["target_stage"],
                )
        result.append(feature)
    return result


@dataclass
class State:
    prompt: str
    part: str = "part"
    stage: str = "DESIGN"
    revision: int = 0
    design: list = field(default_factory=list)
    coarse: dict = field(default_factory=dict)
    nodes: list = field(default_factory=list)
    unsupported: list = field(default_factory=list)
    relations: dict = field(default_factory=dict)
    values: dict = field(default_factory=dict)
    overrides: dict = field(default_factory=dict)
    build_report: dict | None = None

    def facts(self):
        return {
            feature["id"] + "." + item["id"]: {
                k: deepcopy(v)
                for k, v in item.items()
                if k not in ("id", "name", "scope")
            }
            for feature in self.design
            for group in ("dimensions", *QUALITATIVE, "constraints")
            for item in feature.get(group, [])
        }

    def write(self, payload, cards):
        """Validate one complete stage payload; publish only after all checks pass."""
        stage = self.stage
        candidate = deepcopy(self)
        design_ids = [f["id"] for f in self.design]
        if stage == "DESIGN":
            candidate.design = design_features(
                payload, self.prompt, cards.dimension_names()
            )
            candidate.coarse, candidate.nodes, candidate.unsupported = {}, [], []
            candidate.relations, candidate.values, candidate.overrides = {}, {}, {}
        elif stage == "RECALL_COARSE":
            keys(payload, ("choices",), ("choices",), stage)
            choices = mapping(payload["choices"], stage + ".choices")
            if set(choices) != set(design_ids):
                raise LibraryError(
                    stage + ".choices",
                    "one choice for every design feature",
                    list(choices),
                    design_ids,
                )
            for fid, choice in choices.items():
                p = stage + ".choices." + fid
                keys(choice, ("candidates", "unsupported", "reason"), (), p)
                if choice.get("unsupported") is True:
                    text(choice.get("reason"), p + ".reason")
                    if choice.get("candidates"):
                        raise LibraryError(
                            p, "candidates or unsupported, not both", choice
                        )
                else:
                    selected = choice.get("candidates")
                    if not isinstance(selected, list) or not 1 <= len(selected) <= 3:
                        raise LibraryError(
                            p + ".candidates",
                            "1–3 registered operation IDs",
                            selected,
                            cards.library.ops,
                        )
                    if any(
                        not isinstance(op, str) or op not in cards.library.ops
                        for op in selected
                    ) or len(set(selected)) != len(selected):
                        raise LibraryError(
                            p + ".candidates",
                            "unique registered operation IDs",
                            selected,
                            cards.library.ops,
                        )
            candidate.coarse = deepcopy(choices)
            candidate.nodes, candidate.unsupported = [], []
            candidate.relations, candidate.values, candidate.overrides = {}, {}, {}
        elif stage == "RECALL_FINE":
            keys(payload, ("nodes", "unsupported"), ("nodes",), stage)
            nodes, unsupported = payload["nodes"], payload.get("unsupported", [])
            if not isinstance(nodes, list) or not isinstance(unsupported, list):
                raise LibraryError(stage, "nodes and unsupported lists", payload)
            seen, covered = set(), set()
            for index, node in enumerate(nodes):
                p = f"{stage}.nodes[{index}]"
                keys(
                    node,
                    ("id", "implements", "op", "variant"),
                    ("id", "implements", "op"),
                    p,
                )
                nid = identifier(node["id"], p + ".id")
                if nid in seen:
                    raise LibraryError(p + ".id", "unique node ID", nid)
                seen.add(nid)
                implements = node["implements"]
                if (
                    not isinstance(implements, list)
                    or not implements
                    or any(fid not in design_ids for fid in implements)
                ):
                    raise LibraryError(
                        p + ".implements",
                        "nonempty list of declared design features",
                        implements,
                        design_ids,
                    )
                for fid in implements:
                    allowed = cards.neighbors(self.coarse[fid].get("candidates", []))
                    if node["op"] not in allowed:
                        raise LibraryError(
                            p + ".op",
                            "coarse shortlist or its disclosed neighbors",
                            node["op"],
                            allowed,
                        )
                mapping(node.get("variant", {}), p + ".variant")
                covered.update(implements)
            for i, item in enumerate(unsupported):
                keys(
                    item,
                    ("feature", "reason"),
                    ("feature", "reason"),
                    f"{stage}.unsupported[{i}]",
                )
                if item["feature"] not in design_ids or item["feature"] in covered:
                    raise LibraryError(
                        stage + ".unsupported",
                        "unimplemented declared feature",
                        item["feature"],
                        design_ids,
                    )
                text(item["reason"], stage + ".unsupported.reason")
                covered.add(item["feature"])
            if covered != set(design_ids):
                raise LibraryError(
                    stage + ".nodes",
                    "every design feature implemented or explicitly unsupported",
                    sorted(covered),
                    design_ids,
                )
            candidate.nodes, candidate.unsupported = (
                deepcopy(nodes),
                deepcopy(unsupported),
            )
            candidate.relations, candidate.values, candidate.overrides = {}, {}, {}
        elif stage == "RELATION":
            keys(payload, ("nodes",), ("nodes",), stage)
            nodes = mapping(payload["nodes"], stage + ".nodes")
            ids = [n["id"] for n in self.nodes]
            if set(nodes) != set(ids):
                raise LibraryError(
                    stage + ".nodes",
                    "one relation entry per issued node",
                    list(nodes),
                    ids,
                )
            for nid, item in nodes.items():
                keys(item, ("relations",), ("relations",), stage + ".nodes." + nid)
                if not isinstance(item["relations"], list):
                    raise LibraryError(
                        stage + ".nodes." + nid + ".relations",
                        "relation list",
                        item["relations"],
                    )
            candidate.relations = deepcopy(nodes)
            candidate.values, candidate.overrides = {}, {}
        elif stage == "PARAM":
            keys(payload, ("values", "override_defaults"), (), stage)
            # Lowerer validates writable field IDs and permissions before publication.
            candidate.values.update(
                deepcopy(mapping(payload.get("values", {}), stage + ".values"))
            )
            candidate.overrides.update(
                deepcopy(
                    mapping(
                        payload.get("override_defaults", {}),
                        stage + ".override_defaults",
                    )
                )
            )
        else:
            raise LibraryError(
                "stage", "editable stage; use back to revise BUILD", stage, STAGES[:-1]
            )
        candidate.revision += 1
        candidate.build_report = None
        return candidate
