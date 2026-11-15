"""Public delete/default recovery after the existing repair budget is exhausted.

No truth, CAD, model, host/intent selection, or unstated numerical decisions.
Canonical contracts still validate every surviving item and the final graph.
"""

from copy import deepcopy
import re
from gopr.oplib.errors import LibraryError
from gopr.oplib.graph import Reference
from .plan import STAGES, ledger_features
from .state import identifier
from .bindings import write_canonical, numeric_schema


def base_id(state, cards):
    bases = [
        n["id"]
        for n in state.nodes
        if cards.library.ops[n["op"]].effect == "add"
        and n["id"] in state.relations
        and (
            not any(
                (
                    cards.library.relations[k].category == "placement"
                    for r in state.relations[n["id"]]["relations"]
                    for k in r
                    if k in cards.library.relations
                )
            )
        )
    ]
    return bases[0] if len(bases) == 1 else None


def _refs(value):
    if isinstance(value, str):
        try:
            yield Reference.parse(value, "dependency").node
        except LibraryError:
            return
    elif isinstance(value, dict):
        for child in value.values():
            yield from _refs(child)
    elif isinstance(value, list):
        for child in value:
            yield from _refs(child)


def _numeric_refs(atom):
    if not isinstance(atom, dict):
        return
    if isinstance(atom.get("ref"), str):
        yield atom["ref"].split(".", 1)[0]
    if isinstance(atom.get("expr"), dict):
        for child in atom["expr"].get("args", []):
            yield from _numeric_refs(child)


def _merge(stage, old, new):
    result = deepcopy(old)
    if stage == "DESIGN":
        rows = {
            f["id"]: f
            for f in result.get("features", [])
            if isinstance(f, dict) and "id" in f
        }
        for f in new.get("features", []):
            if isinstance(f, dict) and "id" in f:
                rows[f["id"]] = {**rows.get(f["id"], {}), **deepcopy(f)}
        result["features"] = list(rows.values())
    elif stage == "RECALL_FINE":
        rows = {
            n["id"]: n
            for n in result.get("nodes", [])
            if isinstance(n, dict) and "id" in n
        }
        for n in new.get("nodes", []):
            if isinstance(n, dict) and "id" in n:
                rows[n["id"]] = {**rows.get(n["id"], {}), **deepcopy(n)}
        result["nodes"] = list(rows.values())
        result["unsupported"] = deepcopy(
            new.get("unsupported", result.get("unsupported", []))
        )
    else:
        for key, value in new.items():
            if isinstance(value, dict) and isinstance(result.get(key, {}), dict):
                result[key] = {**result.get(key, {}), **deepcopy(value)}
            else:
                result[key] = deepcopy(value)
    return result


class Recovery:
    def __init__(self, env, syntax=None, parameter_recovery=None):
        self.env, self.syntax = (env, syntax)
        self.parameter_recovery = parameter_recovery
        self.drafts = {}
        self.raw = {}
        self.events = []
        self.guides = {}
        self.base_unavailable = False

    def observe_raw(self, stage, payload):
        if isinstance(payload, dict):
            self.raw[stage] = deepcopy(payload)

    def snapshot(self):
        return deepcopy(
            {
                k: getattr(self, k)
                for k in ("drafts", "raw", "events", "guides", "base_unavailable")
            }
        )

    def restore(self, snapshot):
        for k in ("drafts", "raw", "events", "guides", "base_unavailable"):
            if k in snapshot:
                setattr(self, k, deepcopy(snapshot[k]))

    def observe(self, stage, payload):
        if isinstance(payload, dict):
            self.drafts[stage] = _merge(stage, self.drafts.get(stage, {}), payload)

    def write_stage(self, payload):
        stage = self.env.state.stage
        self.observe(stage, payload)
        write_canonical(self.env, payload)
        for later in STAGES[STAGES.index(stage) + 1 :]:
            self.drafts.pop(later, None)

    def _event(self, stage, **data):
        self.events.append({"stage": stage, **deepcopy(data)})

    def summary(self):
        removed = sorted(
            {
                n
                for e in self.events
                if e.get("published", True)
                for n in e.get("removed_nodes", [])
            }
        )
        defaults = sorted(
            {
                n
                for e in self.events
                if e.get("published", True)
                for n in e.get("default_fields", [])
            }
        )
        return {
            "events": deepcopy(self.events),
            "removed_nodes": removed,
            "removed_node_count": len(removed),
            "default_fields": defaults,
            "default_field_count": len(defaults),
            "unaligned_quote_count": sum(
                (
                    e.get("unaligned_quotes", 0)
                    for e in self.events
                    if e.get("published", True)
                )
            ),
            "base_unavailable": self.base_unavailable,
            "degraded": bool(self.events),
        }

    def _unsupported(self):
        state = self.env.state
        supported = {f for n in state.nodes for f in n["implements"]}
        previous = {x["feature"]: x for x in state.unsupported}
        state.unsupported = [
            previous.get(
                f["id"], {"feature": f["id"], "reason": "degraded: no remaining node"}
            )
            for f in state.design
            if f["id"] not in supported
        ]

    def _remove(self, node, stage):
        state = self.env.state
        ids = {n["id"] for n in state.nodes}
        if node not in ids:
            return False
        base = base_id(state, self.env.cards)
        gone = {node}
        while True:
            expanded = gone | {
                n["id"]
                for n in state.nodes
                if set(_refs(state.relations.get(n["id"], {}))) & gone
                or any(
                    (
                        k.startswith(n["id"] + ".") and set(_numeric_refs(v)) & gone
                        for k, v in {**state.values, **state.overrides}.items()
                    )
                )
            }
            if expanded == gone:
                break
            gone = expanded
        if base in gone:
            self.base_unavailable = True
            return False
        state.nodes = [n for n in state.nodes if n["id"] not in gone]
        state.relations = {n: v for n, v in state.relations.items() if n not in gone}
        state.values = {
            k: v for k, v in state.values.items() if k.split(".")[0] not in gone
        }
        state.overrides = {
            k: v for k, v in state.overrides.items() if k.split(".")[0] not in gone
        }
        self._unsupported()
        self._event(stage, removed_nodes=sorted(gone))
        return True

    def _done(self, stage, ready, reason=""):
        if not ready and (not self.env.state.nodes) and (stage != "DESIGN"):
            self.base_unavailable = True
        return {
            "ready": ready,
            "reason": reason,
            "base_unavailable": self.base_unavailable,
            "summary": self.summary(),
        }

    def _implicit_base(self, raw, payload):
        rows = payload.get("nodes", {})
        add = [
            n["id"]
            for n in self.env.state.nodes
            if self.env.cards.library.ops[n["op"]].effect == "add"
        ]
        if not isinstance(rows, dict) or not isinstance(raw, dict):
            return payload
        if any(
            (
                n in rows
                and (
                    not any(
                        (
                            k in r
                            for r in rows[n].get("relations", [])
                            for k in ("on_face", "on_surface", "on_edge")
                        )
                    )
                )
                for n in add
            )
        ):
            return payload
        for nid in add:
            if nid not in raw or (isinstance(raw[nid], dict) and (not raw[nid])):
                rows[nid] = {"relations": []}
                self._event("RELATION", implicit_base_nodes=[nid])
                break
        return payload

    def _payload(self, stage):
        result = deepcopy(self.drafts.get(stage, {}))
        raw = self.raw.get(stage)
        if not raw:
            return result
        from .interface import canonical

        canonical = self.syntax or canonical
        from .tool_json import form_payload

        source = form_payload(stage, raw)
        blind_raw = (
            stage == "RELATION"
            and self.syntax
            and isinstance(source.get("edges"), list)
            and any(
                (
                    isinstance(e, dict) and e.get("relation") == "blind"
                    for e in source["edges"]
                )
            )
        )
        if stage == "PARAM" and self.parameter_recovery:
            recovered, discarded = self.parameter_recovery(source, self.env)
            for name in discarded:
                for channel in ("values", "override_defaults"):
                    result.get(channel, {}).pop(name, None)
            if discarded:
                self._event(stage, discarded_fields=discarded)
            return _merge(stage, result, recovered)
        if stage == "PARAM":
            converted = {}
            conflicts = set()
            for channel in ("values", "override_defaults"):
                for key, value in (
                    source.get(channel, {}).items()
                    if isinstance(source.get(channel, {}), dict)
                    else []
                ):
                    try:
                        item = canonical(
                            stage,
                            {channel: {key: value}},
                            self.env.cards,
                            self.env.state,
                        )
                    except LibraryError:
                        self._event(stage, discarded_fields=[key])
                        continue
                    for dest, fields in item.items():
                        for name, atom in fields.items():
                            if name in converted and converted[name] != (dest, atom):
                                conflicts.add(name)
                            converted[name] = (dest, atom)
            for name, (dest, atom) in converted.items():
                if name in conflicts:
                    for channel in ("values", "override_defaults"):
                        result.get(channel, {}).pop(name, None)
                    self._event(stage, discarded_fields=[name])
                    continue
                result.setdefault(dest, {})[name] = atom
        elif not result or blind_raw:
            if stage == "DESIGN":
                result = source
            elif stage == "RECALL_FINE":
                result = {"nodes": [], "unsupported": source.get("unsupported", [])}
                for node in source.get("nodes", []):
                    try:
                        result["nodes"] += canonical(
                            stage, {"nodes": [node]}, self.env.cards, self.env.state
                        )["nodes"]
                    except LibraryError:
                        self._event(
                            stage,
                            discarded_nodes=[
                                node.get("id", "?") if isinstance(node, dict) else "?"
                            ],
                        )
            elif stage == "RELATION" and isinstance(source.get("edges"), list):
                result.setdefault("nodes", {})
                groups = {}
                for edge in source["edges"]:
                    if isinstance(edge, dict) and isinstance(edge.get("node"), str):
                        groups.setdefault(edge["node"], []).append(edge)
                for nid, edges in groups.items():
                    try:
                        result["nodes"].update(
                            canonical(
                                stage, {"edges": edges}, self.env.cards, self.env.state
                            )["nodes"]
                        )
                    except LibraryError as error:
                        if getattr(error, "extent_conflict", False) or (
                            self.syntax
                            and any((e.get("relation") == "blind" for e in edges))
                        ):
                            result["nodes"].pop(nid, None)
                        self._event(stage, discarded_relations=[nid])
            else:
                try:
                    result = canonical(stage, source, self.env.cards, self.env.state)
                except LibraryError:
                    pass
        return result

    def recover(self, stage):
        original = deepcopy(self.env.state)
        first_event = len(self.events)
        self.env.state = deepcopy(original)
        try:
            result = self._recover(stage)
        except (LibraryError, ValueError, TypeError, KeyError) as error:
            result = self._done(
                stage, False, "unlocated contract failure: " + str(error)
            )
        if not result["ready"]:
            self.env.state = original
            for event in self.events[first_event:]:
                event["published"] = False
            result["summary"] = self.summary()
        return result

    def _recover(self, stage):
        if stage == "DESIGN":
            return self._design()
        try:
            payload = self._payload(stage)
        except (LibraryError, ValueError, TypeError, KeyError):
            payload = {}
        if stage == "RECALL_COARSE":
            return self._coarse(payload)
        if stage == "RECALL_FINE":
            return self._fine(payload)
        if stage == "RELATION":
            self.env.state.relations = deepcopy(
                payload.get("nodes", self.env.state.relations)
            )
            if base_id(self.env.state, self.env.cards) is None:
                self.base_unavailable = True
                return self._done(stage, False, "no legal base relation")
            for n in list(self.env.state.nodes):
                if n["id"] not in {x["id"] for x in self.env.state.nodes}:
                    continue
                if n["id"] not in self.env.state.relations and (
                    not self._remove(n["id"], stage)
                ):
                    return self._done(stage, False, "base relation unavailable")
            self.env.state.values = {}
            self.env.state.overrides = {}
        elif stage == "PARAM":
            self.env.state.values.update(deepcopy(payload.get("values", {})))
            self.env.state.overrides.update(
                deepcopy(payload.get("override_defaults", {}))
            )
        return self._numeric_or_relation(stage)

    def _design(self):
        state = self.env.state
        rows = []
        raw = self._payload("DESIGN")
        for feature in raw.get("features", []):
            try:
                header = {k: deepcopy(feature[k]) for k in ("id", "term", "shape")}
                header["ledger"] = []
                ledger_features({"features": [header]}, state.prompt)
            except (KeyError, TypeError, LibraryError):
                self._event(
                    "DESIGN",
                    discarded_features=[
                        feature.get("id", "?") if isinstance(feature, dict) else "?"
                    ],
                )
                continue
            for atom in feature.get("ledger", []):
                candidate = {**header, "ledger": header["ledger"] + [deepcopy(atom)]}
                try:
                    ledger_features({"features": [candidate]}, state.prompt)
                    header = candidate
                except LibraryError as error:
                    self._event(
                        "DESIGN",
                        feature=header["id"],
                        unaligned_quotes=int(".quote" in str(error.path)),
                        discarded_fields=[
                            header["id"] + "." + str(atom.get("id", "?"))
                        ],
                    )
            rows.append(header)
            self.guides[header["id"]] = {
                k: deepcopy(feature[k]) for k in ("where", "note") if k in feature
            }
        unique = {r["id"]: r for r in rows}
        if not unique:
            self.base_unavailable = True
            return self._done("DESIGN", False, "no legal feature/base description")
        self.env.write({"features": list(unique.values())})
        return self._done("DESIGN", True)

    def _coarse(self, payload):
        choices = {}
        offered = payload.get("choices", {})
        for feature in self.env.state.design:
            fid = feature["id"]
            value = offered.get(fid, self.env.state.coarse.get(fid, {}))
            valid = False
            if isinstance(value, dict):
                probe = type(self.env)(self.env.state.prompt, self.env.cards)
                probe.state = deepcopy(self.env.state)
                probe.state.design = [feature]
                try:
                    probe.write({"choices": {fid: value}})
                    valid = True
                except (LibraryError, TypeError):
                    pass
            if valid:
                choices[fid] = deepcopy(value)
            else:
                choices[fid] = {
                    "unsupported": True,
                    "reason": "degraded: no legal operator choice",
                }
                self._event("RECALL_COARSE", unsupported_features=[fid])
        self.env.write({"choices": choices})
        return self._done("RECALL_COARSE", True)

    def _fine(self, payload):
        nodes = []
        unsupported = deepcopy(payload.get("unsupported", []))
        state = self.env.state
        protected = base_id(state, self.env.cards)
        for node in payload.get("nodes", []):
            node = deepcopy(node)
            try:
                identifier(node["id"], "node.id")
                spec = self.env.cards.library.ops[node["op"]]
                if not node.get("implements") or any(
                    (f not in state.coarse for f in node["implements"])
                ):
                    raise ValueError()
            except (KeyError, TypeError, ValueError, LibraryError):
                if isinstance(node, dict) and node.get("id") == protected:
                    self.base_unavailable = True
                    return self._done(
                        "RECALL_FINE", False, "base structural decision unavailable"
                    )
                self._event(
                    "RECALL_FINE",
                    discarded_nodes=[
                        node.get("id", "?") if isinstance(node, dict) else "?"
                    ],
                )
                continue
            for _ in range(len(spec.params) + 1):
                probe = type(self.env)(state.prompt, self.env.cards)
                probe.state = deepcopy(state)
                probe.state.design = [
                    f for f in state.design if f["id"] in node["implements"]
                ]
                try:
                    probe.write({"nodes": [node]})
                    nodes.append(node)
                    break
                except (LibraryError, TypeError, KeyError) as error:
                    variant = node.get("variant", {})
                    bad = (
                        set(variant) - set(spec.params)
                        if isinstance(variant, dict)
                        else {"?"}
                    )
                    key = next(
                        (
                            k
                            for k in spec.params
                            if ".params." + k in str(getattr(error, "path", ""))
                        ),
                        None,
                    )
                    if not bad and key and ("default" in spec.params[key]):
                        variant[key] = deepcopy(spec.params[key]["default"])
                        self._event(
                            "RECALL_FINE",
                            default_fields=[node["id"] + ".variant." + key],
                        )
                        continue
                    if node["id"] == protected:
                        self.base_unavailable = True
                        return self._done(
                            "RECALL_FINE", False, "base structural decision unavailable"
                        )
                    self._event("RECALL_FINE", removed_nodes=[node["id"]])
                    break
        state.nodes = nodes
        state.relations = {}
        state.values = {}
        state.overrides = {}
        state.unsupported = [
            u
            for u in unsupported
            if isinstance(u, dict)
            and u.get("feature") in {f["id"] for f in state.design}
        ]
        self._unsupported()
        if not any(
            (self.env.cards.library.ops[n["op"]].effect == "add" for n in nodes)
        ):
            self.base_unavailable = True
            return self._done("RECALL_FINE", False, "no legal additive base operator")
        self.env.write({"nodes": nodes, "unsupported": state.unsupported})
        return self._done("RECALL_FINE", True)

    def _numeric_or_relation(self, stage):
        state = self.env.state
        for _ in range(
            1
            + sum(
                (len(self.env.cards.library.ops[n["op"]].params) for n in state.nodes)
            )
            + len(state.nodes) * 30
        ):
            try:
                prepared = self.env.prepared()
                pending = [
                    k
                    for k in prepared.pending
                    if stage == "PARAM"
                    or prepared.pending[k].get("owner") == "RELATION"
                ]
                if not pending:
                    if stage == "PARAM":
                        self.env.compile()
                    return self._done(stage, True)
                path = pending[0]
            except LibraryError as error:
                path = str(error.path)
                fields = [
                    f for f in {**state.values, **state.overrides} if path.startswith(f)
                ]
                if fields:
                    field = max(fields, key=len)
                    schema = numeric_schema(field, state, self.env.cards)
                    state.values.pop(field, None)
                    state.overrides.pop(field, None)
                    self._event(
                        stage,
                        discarded_fields=[field],
                        default_fields=[field]
                        if "default" in schema or "default_from" in schema
                        else [],
                    )
                    continue
            owner = next(
                (
                    n["id"]
                    for n in state.nodes
                    if re.search(
                        "(?<![A-Za-z0-9_])" + re.escape(n["id"]) + "(?![A-Za-z0-9_])",
                        path,
                    )
                ),
                None,
            )
            if owner and self._remove(owner, stage):
                continue
            if owner == base_id(state, self.env.cards):
                self.base_unavailable = True
            return self._done(
                stage, False, "base or unlocated contract failure: " + path
            )
        return self._done(stage, False, "bounded recovery did not settle")

    def build_failure(self, report):
        state = self.env.state
        node = (report.get("public_execution_locus") or {}).get("node")
        if node not in {n["id"] for n in state.nodes}:
            path = str((report.get("error") or {}).get("path", ""))
            matches = [
                n["id"]
                for n in state.nodes
                if re.search(
                    "(?<![A-Za-z0-9_])" + re.escape(n["id"]) + "(?![A-Za-z0-9_])", path
                )
            ]
            node = matches[0] if len(matches) == 1 else None
        if node and self._remove(node, "BUILD"):
            return self._numeric_or_relation("PARAM")
        return self._done("BUILD", False, "base or unlocated native failure")

    def components(self, repairs):
        from .prompts import components

        rendered = (
            self.env.presentation_components(self.env, repairs)
            if hasattr(self.env, "presentation_components")
            else components(self.env, repairs)
        )
        if self.events:
            rendered["graph"] += (
                "\nDEGRADED "
                + str(self.summary()["removed_nodes"])
                + " removed; unsupported parts were not solved."
            )
        return rendered
