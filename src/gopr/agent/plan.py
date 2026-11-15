"""Stage contracts for feature intent, typed operations, relations and bound parameters."""

from copy import deepcopy
from dataclasses import dataclass
import math
import operator

from gopr.oplib.errors import LibraryError
from gopr.oplib.spec import keys
from gopr.oplib.graph import parse
from .cards import Cards
from .state import State, STAGES, identifier, text, quoted
from .lower import _Lower


KINDS = ("dimension", "range", "count", "standard", "relation", "functional", None)


def ledger_features(payload, prompt):
    keys(payload, ("features",), ("features",), "DESIGN")
    features = payload["features"]
    if not isinstance(features, list) or not features:
        raise LibraryError("DESIGN.features", "nonempty feature list", features)
    result, seen = deepcopy(features), set()
    for i, f in enumerate(result):
        p = f"DESIGN.features[{i}]"
        keys(f, ("id", "term", "shape", "ledger"), ("id", "term", "shape", "ledger"), p)
        fid = identifier(f["id"], p + ".id")
        if fid in seen:
            raise LibraryError(p + ".id", "unique feature id", fid)
        seen.add(fid)
        text(f["term"], p + ".term")
        text(f["shape"], p + ".shape")
        if not isinstance(f["ledger"], list):
            raise LibraryError(p + ".ledger", "list", f["ledger"])
        names = set()
        for j, atom in enumerate(f["ledger"]):
            q = p + f".ledger[{j}]"
            keys(
                atom,
                ("id", "quote", "kind", "value", "unit"),
                ("id", "quote", "kind", "value"),
                q,
            )
            aid = identifier(atom["id"], q + ".id")
            if aid in names:
                raise LibraryError(q + ".id", "unique ledger id inside feature", aid)
            names.add(aid)
            quoted(atom, prompt, q)
            kind, value = atom["kind"], atom["value"]
            valid_number = lambda v: type(v) in (int, float) and math.isfinite(v)
            valid = kind in KINDS
            if kind == "dimension":
                valid = valid_number(value)
            elif kind == "count":
                valid = type(value) is int
            elif kind == "range":
                valid = (
                    isinstance(value, dict)
                    and set(value) == {"min", "max"}
                    and all(valid_number(x) for x in value.values())
                    and value["min"] <= value["max"]
                )
            elif kind == "standard":
                valid = isinstance(value, str) and bool(value.strip())
            elif kind in ("relation", "functional"):
                valid = isinstance(value, (str, dict))
            elif kind is None:
                valid = value is None
            if not valid:
                raise LibraryError(
                    q + ".value", "value type matching ledger kind", value, list(KINDS)
                )
            if atom.get("unit") is not None:
                text(atom["unit"], q + ".unit")
    return result


@dataclass
class PlanState(State):
    def facts(self):
        return {
            f["id"] + "." + a["id"]: deepcopy(a)
            for f in self.design
            for a in f.get("ledger", [])
        }

    def write(self, payload, cards):
        if self.stage != "DESIGN":
            return super().write(payload, cards)
        c = deepcopy(self)
        c.design = ledger_features(payload, self.prompt)
        c.coarse, c.nodes, c.unsupported = {}, [], []
        c.relations, c.values, c.overrides, c.build_report = {}, {}, {}, None
        c.revision += 1
        return c


def normal_unit(value, unit, path):
    units = {
        "mm": ("mm", 1),
        "cm": ("mm", 10),
        "m": ("mm", 1000),
        "in": ("mm", 25.4),
        "inch": ("mm", 25.4),
        "degree": ("degree", 1),
        "deg": ("degree", 1),
        "°": ("degree", 1),
        "rad": ("degree", 180 / math.pi),
    }
    if unit is None:
        return value, None
    if unit not in units:
        raise LibraryError(path + ".unit", "supported length/angle unit", unit, units)
    canonical, factor = units[unit]
    return value * factor, canonical


class PlanLower(_Lower):
    strict_copy_source = False

    def _bind_dimensions(self):
        # The ledger records requirements; PARAM explicitly binds them to fields.
        self.copy_refs.update(
            k for k, v in self.facts.items() if v.get("kind") == "count"
        )

    def resolve(self, atom, path):
        return self._resolve(atom, path, set(), False)

    def _resolve(self, atom, path, seen, derived):
        if not isinstance(atom, dict):
            raise LibraryError(path, "ref, derived expr, or source-bearing value", atom)
        if set(atom) == {"ref"}:
            ref = atom["ref"]
            if not isinstance(ref, str):
                raise LibraryError(path + ".ref", "ledger or parameter id", ref)
            if ref in seen:
                raise LibraryError(path + ".ref", "acyclic expression references", ref)
            if ref in self.facts:
                a = self.facts[ref]
                value = a.get("value")
                if type(value) not in (int, float):
                    raise LibraryError(
                        path + ".ref",
                        "numeric ledger entry; explicitly derive relative constraints",
                        ref,
                    )
                value, unit = normal_unit(value, a.get("unit"), path)
                return {
                    "value": value,
                    "unit": unit,
                    "source": "stated",
                    "ref": ref,
                    "quote": a["quote"],
                }
            # Range endpoints are explicit addressable ledger fields.
            parent, _, endpoint = ref.rpartition(".")
            if (
                parent in self.facts
                and endpoint in ("min", "max")
                and self.facts[parent]["kind"] == "range"
            ):
                a = self.facts[parent]
                value, unit = normal_unit(a["value"][endpoint], a.get("unit"), path)
                return {
                    "value": value,
                    "unit": unit,
                    "source": "stated",
                    "ref": ref,
                    "quote": a["quote"],
                }
            if ref in self.inputs:
                return self._resolve(self.inputs[ref], path, seen | {ref}, derived)
            if ref in self.provenance and "value" in self.provenance[ref]:
                return deepcopy(self.provenance[ref])
            raise LibraryError(
                path + ".ref",
                "existing ledger or parameter id",
                ref,
                list(self.facts) + list(self.inputs),
            )
        if "expr" in atom:
            e = atom["expr"]
            if (
                set(atom) - {"expr", "source"}
                or atom.get("source", "derived") != "derived"
                or not isinstance(e, dict)
                or set(e) != {"op", "args"}
                or not isinstance(e["args"], list)
            ):
                raise LibraryError(path + ".expr", "{op,args:[ref or expr,...]}", e)
            ops = {
                "add": operator.add,
                "subtract": operator.sub,
                "multiply": operator.mul,
                "divide": operator.truediv,
                "min": min,
                "max": max,
            }
            if e["op"] not in ops or len(e["args"]) != 2:
                raise LibraryError(
                    path + ".expr",
                    "binary arithmetic with ledger/parameter refs",
                    e,
                    ops,
                )
            args = [self._resolve(a, path, seen, True) for a in e["args"]]
            if e["op"] in ("add", "subtract", "min", "max") and args[0].get(
                "unit"
            ) != args[1].get("unit"):
                raise LibraryError(
                    path + ".unit",
                    "compatible expression units",
                    [a.get("unit") for a in args],
                )
            value = ops[e["op"]](*(a["value"] for a in args))
            unit = args[0].get("unit") or args[1].get("unit")
            if e["op"] == "divide" and args[0].get("unit") == args[1].get("unit"):
                unit = None
            if e["op"] == "multiply" and all(a.get("unit") for a in args):
                raise LibraryError(path + ".unit", "scalar times length/angle", e)
            if not math.isfinite(value):
                raise LibraryError(path, "finite expression result", value)
            return {
                "value": value,
                "unit": unit,
                "source": "derived",
                "expr": deepcopy(e),
            }
        if derived:
            raise LibraryError(
                path, "derived expressions reference ledger/parameters only", atom
            )
        if atom.get("source") not in ("chosen", "stated"):
            raise LibraryError(path + ".source", "chosen, stated, ref or expr", atom)
        if atom["source"] == "stated":
            # Explicit stated PARAM values need a real ledger identity.
            if "ref" not in atom:
                raise LibraryError(path + ".ref", "ledger id for stated value", atom)
            return self._resolve({"ref": atom["ref"]}, path, seen, False)
        if set(atom) - {"value", "source", "reason", "unit"}:
            raise LibraryError(
                path, "only value/source/reason/unit for chosen parameters", atom
            )
        if type(atom.get("value")) not in (int, float) or not math.isfinite(
            atom["value"]
        ):
            raise LibraryError(path + ".value", "finite number", atom.get("value"))
        text(atom.get("reason"), path + ".reason")
        value, unit = normal_unit(atom["value"], atom.get("unit"), path)
        return {**deepcopy(atom), "value": value, "unit": unit}


class PlanEnvironment:
    def __init__(self, prompt, cards=None):
        self.state = PlanState(prompt)
        self.cards = cards or Cards()

    def prepared(self, state=None):
        return PlanLower(state or self.state, self.cards).run()

    def write(self, payload):
        candidate = self.state.write(payload, self.cards)
        if candidate.stage in ("RECALL_FINE", "RELATION", "PARAM"):
            prepared = self.prepared(candidate)
            if candidate.stage == "PARAM" and prepared.pending:
                raise LibraryError(
                    next(iter(prepared.pending)),
                    "all required numeric fields supplied",
                    None,
                    prepared.pending,
                )
        self.state = candidate

    def advance(self):
        stage = self.state.stage
        self.state.stage = STAGES[STAGES.index(stage) + 1]

    def compile(self):
        p = self.prepared()
        if p.pending:
            raise LibraryError(
                next(iter(p.pending)), "complete fields before BUILD", None, p.pending
            )
        return parse(p.native_graph, self.cards.library), p

    def memory(self):
        from .prompts import graph_memory

        return graph_memory(self.state)
