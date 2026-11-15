"""One write plus at most three repairs per stage; one attributable rollback."""

from contextlib import contextmanager
from dataclasses import asdict
from difflib import SequenceMatcher
from pathlib import Path
import json
import os
import re
import time
import uuid

try:
    import fcntl
except ImportError:  # pragma: no cover - non-POSIX fallback
    fcntl = None

from gopr.oplib.errors import LibraryError
from .plan import PlanEnvironment, STAGES
from .prompts import compact, components
from .messages import count_qwen
from .loop import action
from .vllm_uds import NotDispatched
from .build_worker import NativeBuildFailure, build_isolated


@contextmanager
def cad_lock(path):
    if fcntl is None:
        yield
        return
    # A native suite may already own the lock in its launcher. Reuse only the
    # explicitly handed-off open description, with the requested inode checked.
    # The outer owner controls its lifetime; never unlock that descriptor here.
    inherited = os.environ.get("GOPR_CAD_LOCK_PATH")
    if inherited and Path(inherited).resolve() == Path(path).resolve():
        try:
            descriptor = int(os.environ["GOPR_CAD_LOCK_FD"])
            held = os.fstat(descriptor)
            requested = os.stat(path)
            if (held.st_dev, held.st_ino) != (requested.st_dev, requested.st_ino):
                raise ValueError("different lock inode")
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, KeyError, ValueError) as error:
            raise RuntimeError("Invalid inherited CAD lock: " + str(error)) from error
        yield
        return
    with open(path, "a", encoding="utf-8") as stream:
        fcntl.flock(stream, fcntl.LOCK_EX)
        yield


def relation_repair(error, env, payload):
    """Cite the rejected edge and its public format, never choose a replacement."""
    ids = [n["id"] for n in env.state.nodes]
    syntax = (
        "Write edges for issued nodes "
        + compact(ids)
        + " only; include every issued node and create no new nodes. Each edge is {node,relation,...card fields}."
    )
    match = re.match(
        r"^([^.]+)\.relations(?:\.(\d+))?", str(getattr(error, "path", ""))
    )
    if not match or match[1] not in ids or not isinstance(payload, dict):
        return "", syntax
    node = match[1]
    rows = payload.get("nodes", {})
    row = rows.get(node) if isinstance(rows, dict) else None
    relations = row.get("relations") if isinstance(row, dict) else None
    if (
        not isinstance(relations, list)
        or match[2] is None
        or int(match[2]) >= len(relations)
    ):
        return "", syntax
    item = relations[int(match[2])]
    if not isinstance(item, dict) or len(item) != 1:
        return "", syntax
    name, fields = next(iter(item.items()))
    if name not in env.cards.library.relations:
        return "", syntax
    cited = (
        {"node": node, "relation": name, **fields}
        if isinstance(fields, dict)
        else {"node": node, "relation": name, "submitted_fields": fields}
    )
    from .interface import relation_line

    syntax = (
        relation_line(name, env.cards, node)
        + ". Choose matching full ports yourself; numeric decisions belong in PARAM. Preserve all issued nodes."
    )
    expected = str(getattr(error, "expected", ""))
    if expected in ("accepted connection", "supported extent"):
        allowed = [
            r for r in getattr(error, "options", ()) if r in env.cards.library.relations
        ]
        syntax = (
            "Allowed edge formats: "
            + "; ".join(relation_line(r, env.cards, node) for r in allowed)
            if allowed
            else "This node accepts no extent edge; omit the rejected extent edge, keeping its placement."
            if expected == "supported extent"
            else "Use the accepted connection options in the rule; choose the host and ports yourself."
        ) + " Preserve all issued nodes."
    elif expected in (
        "numeric value via PARAM source atom or relation fact/field binding",
        "placeholder for this exact field",
    ):
        from .bindings import readable

        syntax = (
            "Move the numeric decision to PARAM field "
            + readable(str(error.path))
            + ". "
            + relation_line(name, env.cards, node)
        )
    return "; offending edge " + compact(cited)[:650], syntax


def quote_hint(prompt, quote, limit=240):
    """Retrieve a bounded literal public excerpt; never repair a submitted quote."""
    if not isinstance(quote, str) or not quote.strip():
        return None
    query = quote[:320]
    numbers = set(re.findall(r"\d+(?:\.\d+)?", query))
    candidates = []
    for clause in re.split(r"(?<=[.!?;])\s+|\n+", prompt):
        clause = clause.strip()
        if not clause or not numbers.issubset(
            set(re.findall(r"\d+(?:\.\d+)?", clause))
        ):
            continue
        match = SequenceMatcher(
            None, query.casefold(), clause.casefold(), autojunk=False
        )
        if not numbers and match.find_longest_match().size < 3:
            continue
        start = 0
        if len(clause) > limit:
            anchors = [
                m for m in re.finditer(r"\d+(?:\.\d+)?", clause) if m.group() in numbers
            ]
            if anchors:
                lo = min(m.start() for m in anchors)
                hi = max(m.end() for m in anchors)
                if hi - lo > limit:
                    continue
                start = max(0, min(lo - (limit - (hi - lo)) // 2, len(clause) - limit))
            else:
                start = max(
                    0,
                    min(match.find_longest_match().b - limit // 2, len(clause) - limit),
                )
        excerpt = clause[start : start + limit]
        candidates.append((match.ratio(), excerpt))
    return max(candidates, key=lambda item: item[0])[1] if candidates else None


def feedback(error, stage, repeated=False, *, env=None, payload=None):
    path = getattr(error, "path", "response")
    if stage == "PARAM":
        from .bindings import readable

        path = readable(str(path))
    expected = getattr(error, "expected", str(error))
    # Templates illustrate schema syntax only.
    examples = {
        "DESIGN": {
            "features": [
                {"id": "D1", "term": "feature", "shape": "shape", "ledger": []}
            ]
        },
        "RECALL_COARSE": {"D1": ["cylinder"]},
        "RECALL_FINE": {
            "nodes": [{"id": "N1", "op": "cylinder", "implements": ["D1"]}]
        },
        "RELATION": {"edges": [{"node": "N1", "relation": "base"}]},
        "PARAM": {"values": {"N1.d": {"ref": "D1.diameter"}}},
    }
    actual = compact(getattr(error, "actual", None))[:320]
    repeat = " Repeated content: change the indicated field." if repeated else ""
    options = getattr(error, "options", ())
    if stage == "PARAM":
        options = [readable(v) if isinstance(v, str) else v for v in options]
    allowed = "; allowed: " + compact(options)[:380] if options else ""
    citation = ""
    syntax = "Syntax example (retain your own IDs/intent): " + compact(
        examples.get(stage, {})
    )
    if stage == "RELATION" and env is not None:
        citation, syntax = relation_repair(error, env, payload)
    if stage == "DESIGN" and str(path).endswith(".quote") and env is not None:
        hint = quote_hint(env.state.prompt, getattr(error, "actual", None))
        if hint is not None:
            syntax = (
                "Public source excerpt (verbatim; verify which part supports this ledger item): "
                + compact(hint)
                + ". Copy an exact supporting substring in your full write; retain your own IDs and values."
            )
    return f"{path}: submitted {actual}{citation}\nRule: {expected[:500]}{allowed}{repeat}\n{syntax}"


def upstream(error, state, stage):
    """Return an earlier owner only when an actual public ID/path identifies it."""
    path = str(getattr(error, "path", ""))
    owner = None
    for name in STAGES[:-1]:
        if path.startswith(name + ".") and STAGES.index(name) < STAGES.index(stage):
            owner = name
    if owner:
        return owner
    if ".ref" in path and isinstance(getattr(error, "actual", None), str):
        value = error.actual
        if any(value.startswith(f["id"] + ".") for f in state.design):
            return "DESIGN"
    return None


def build_owner(report, state, prepared):
    error = report.get("error") or {}
    path = str(error.get("path", ""))
    mapped = prepared.path_map.get(path, path)
    node = next((n for n in state.nodes if n["id"] in path.split(".")), None)
    if node is None:
        from gopr.oplib.graph import Reference

        try:
            reported = Reference.parse(error.get("reference"), "build.reference")
        except LibraryError:
            return None

        def strings(value):
            if isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                for child in value.values():
                    yield from strings(child)
            elif isinstance(value, (list, tuple)):
                for child in value:
                    yield from strings(child)

        # Compiled relation values contain explicit port references and fixed
        # enum labels, not free-form reasons. Match only the reference reported
        # by the kernel; unspecified instance means all instances in this API.
        for feature in prepared.native_graph["features"].values():
            for value in strings(feature["relations"]):
                try:
                    chosen = Reference.parse(value, "relation.reference")
                except LibraryError:
                    continue
                if (chosen.node, chosen.port) == (
                    reported.node,
                    reported.port,
                ) and chosen.instance in (None, reported.instance):
                    return "RELATION"
        return None
    if ".relations" in mapped:
        return "RELATION"
    if ".params" in mapped:
        return "PARAM"
    return "RECALL_FINE"


def run_case(case, config, tokenizer, client, directory, *, builder=None, cards=None):
    from . import parameters as construction
    from . import feature_view
    from .recovery import Recovery

    root = Path(directory)
    root.mkdir(parents=True, exist_ok=False)
    env = PlanEnvironment(case["prompt"], cards)
    started = time.monotonic()
    turn = dispatched = known = deletion_rebuilds = 0
    rollback_used = entered_build = False
    recovery = Recovery(
        env,
        syntax=construction.canonical,
        parameter_recovery=construction.recover_parameters,
    )
    error_retries = 0
    continuations = 0
    model_decisions = 0
    usage = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    length = 0
    first_failure = None
    log = (root / "trace.jsonl").open("x", encoding="utf-8")
    identity = uuid.uuid4().hex

    def emit(kind, **data):
        log.write(
            json.dumps(
                {"kind": kind, "time": time.time(), **data},
                ensure_ascii=False,
                allow_nan=False,
            )
            + "\n"
        )
        log.flush()

    emit("case", prompt_id=case["id"], prompt=case["prompt"])
    status = "failed"
    reason = ""
    build_report = None
    pending_repairs = []
    numeric_sources = {}
    try:
        while True:
            stage = env.state.stage
            if stage == "BUILD":
                entered_build = True
                build_report = None
                build_error_path = "BUILD"
                emit("build_started", stage=stage)
                try:
                    graph, prepared = env.compile()
                    native_library = getattr(env, "native_library", env.cards.library)
                    if builder is None:
                        with cad_lock(config["cad_lock"]):
                            suffix = (
                                "_degraded" + str(deletion_rebuilds)
                                if deletion_rebuilds
                                else ""
                            )
                            build_report = build_isolated(
                                graph,
                                native_library,
                                root / f"build_{turn}{suffix}",
                                graph_feedback=True,
                            )
                    else:
                        build_report = builder(
                            graph,
                            native_library,
                            root / f"build_{turn}_degraded{deletion_rebuilds}",
                        )
                    emit("build", stage=stage, report=build_report)
                    if build_report.get("ok"):
                        status = "built"
                        break
                    reason = str(build_report.get("error", "build failed"))
                    owner = build_owner(build_report, env.state, prepared)
                except NativeBuildFailure as e:
                    status = "infrastructure"
                    reason = str(e)
                    emit("build_infrastructure_error", stage=stage, error=reason)
                    first_failure = first_failure or {
                        "stage": stage,
                        "turn": turn,
                        "evidence": reason,
                    }
                    break
                except Exception as e:
                    build_error_path = str(getattr(e, "path", "BUILD"))
                    reason = str(e)
                    owner = upstream(e, env.state, "BUILD")
                    emit("build_error", stage=stage, error=reason)
                first_failure = first_failure or {
                    "stage": "BUILD",
                    "turn": turn,
                    "evidence": reason,
                }
                if (
                    owner
                    and (not rollback_used)
                    and config.get("max_rollbacks", 1)
                    and (not deletion_rebuilds)
                ):
                    pending_repairs = [feedback(LibraryError("BUILD", reason), owner)]
                    rollback_used = True
                    env.state.stage = owner
                    emit("rollback", stage="BUILD", target=owner, evidence=reason)
                    continue
                if deletion_rebuilds < 3:
                    report = build_report or {
                        "error": {"path": build_error_path, "expected": reason}
                    }
                    outcome = recovery.build_failure(report)
                    emit(
                        "degradation",
                        stage="BUILD",
                        outcome=outcome,
                        snapshot=asdict(env.state),
                    )
                    if outcome["ready"]:
                        deletion_rebuilds += 1
                        continue
                break
            repairs, pending_repairs = (pending_repairs, [])
            previous = None
            accepted = False
            target = None
            last_was_error = False
            for attempt in range(config.get("repairs_per_stage", 3) + 1):
                turn += 1
                payload = None
                try:
                    rendered = None
                    rendered = recovery.components(repairs)
                    rendered = construction.components(env, repairs, rendered)
                    rendered = feature_view.components(env, rendered)
                    from .prompts import SYSTEM as SYSTEM_PROMPT

                    ms = [
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {
                            "role": "user",
                            "content": "\n".join(
                                (k.upper() + "\n" + v for k, v in rendered.items())
                            ),
                        },
                    ]
                    schema = construction.tools(env)
                    count = count_qwen(tokenizer, ms, schema, thinking=True)
                    observation_transform = None
                    if count > 8192 and hasattr(construction, "compact_overflow"):
                        alternative = construction.compact_overflow(env, rendered)
                        if alternative is not None:
                            candidate, receipt = alternative
                            candidate_ms = [
                                ms[0],
                                {
                                    "role": "user",
                                    "content": "\n".join(
                                        (
                                            k.upper() + "\n" + v
                                            for k, v in candidate.items()
                                        )
                                    ),
                                },
                            ]
                            candidate_count = count_qwen(
                                tokenizer, candidate_ms, schema, thinking=True
                            )
                            if candidate_count < count:
                                observation_transform = {
                                    **receipt,
                                    "original_input_tokens": count,
                                    "rendered_input_tokens": candidate_count,
                                }
                                rendered, ms, count = (
                                    candidate,
                                    candidate_ms,
                                    candidate_count,
                                )
                                emit(
                                    "observation_compaction",
                                    stage=stage,
                                    turn=turn,
                                    receipt=observation_transform,
                                )
                    if count > 8192:
                        raise LibraryError(
                            "request.tokens",
                            "input <=8192 without truncating prompt/graph",
                            count,
                        )
                    req = {
                        "id": identity + ":" + str(turn),
                        "model": config["model"],
                        "messages": ms,
                        "tools": schema,
                        "thinking": True,
                        "input_tokens": count,
                        "output_limit": 8192,
                        "context_limit": 16384,
                        "parser_forms": "lossless",
                        "generation": {
                            "seed": config["seed"] + turn - 1,
                            "temperature": 0.6,
                            "top_p": 0.95,
                            "top_k": 20,
                        },
                    }
                    if hasattr(tokenizer, "encode"):
                        rendered = rendered or components(env, repairs)
                        req["component_tokens"] = {
                            k: len(tokenizer.encode(v, add_special_tokens=False))
                            for k, v in rendered.items()
                        }
                        req["component_tokens"]["system"] = len(
                            tokenizer.encode(ms[0]["content"], add_special_tokens=False)
                        )
                        req["component_tokens"]["tool_schema"] = len(
                            tokenizer.encode(compact(schema), add_special_tokens=False)
                        )
                    if observation_transform:
                        req["observation_transform"] = observation_transform
                    req["degradation_policy"] = "delete-default"
                    emit(
                        "request",
                        stage=stage,
                        turn=turn,
                        attempt=attempt,
                        error_retry=attempt > 0,
                        request=req,
                    )
                    dispatched += 1
                    if attempt:
                        error_retries += bool(last_was_error)
                        continuations += not last_was_error
                    resp = (
                        client(
                            req,
                            persist=lambda raw: emit(
                                "raw_response", stage=stage, turn=turn, raw=raw
                            ),
                        )
                        if getattr(client, "inline_raw", False)
                        else client(req)
                    )
                    known += 1
                    raw = resp.get("raw", {})
                    u = raw.get("usage", {})
                    for key in usage:
                        usage[key] += u.get(key, 0)
                    finish = raw.get("choices", [{}])[0].get("finish_reason")
                    length += finish == "length"
                    message = raw.get("choices", [{}])[0].get("message", {})
                    reasoning = message.get("reasoning") or ""
                    emit(
                        "response",
                        stage=stage,
                        turn=turn,
                        finish_reason=finish,
                        usage=u,
                        native_raw_path=resp.get("native_raw_path"),
                        message=message.get("content"),
                        reasoning=reasoning,
                        reasoning_length=len(reasoning),
                    )
                    try:
                        from .tool_json import loads

                        decision = action(resp, json_loader=loads)
                    except Exception as e:
                        detail = (
                            "Truncated before complete write: shorten reasoning and output."
                            if finish == "length"
                            else "No complete tool call or malformed arguments: submit write with a JSON object."
                        )
                        raise LibraryError("response", detail, str(e)) from None
                    emit("action", stage=stage, turn=turn, decision=decision)
                    if decision["tool"] != "write":
                        raise LibraryError(
                            "tool",
                            "write only; automatic stage progression",
                            decision["tool"],
                        )
                    payload = decision["arguments"]

                    def decisions(value):
                        if isinstance(value, dict):
                            return sum(
                                (
                                    decisions(v)
                                    for k, v in value.items()
                                    if k
                                    not in (
                                        "id",
                                        "node",
                                        "implements",
                                        "stage",
                                        "quote",
                                        "reason",
                                        "why",
                                        "source",
                                        "unit",
                                        "note",
                                    )
                                )
                            )
                        if isinstance(value, list):
                            return sum(map(decisions, value))
                        return int(value is not None)

                    model_decisions += decisions(payload)
                    recovery.observe_raw(stage, payload)
                    if stage == "PARAM":
                        payload, proposal_sources = construction.convert(payload, env)
                        emit(
                            "numeric_proposal",
                            stage=stage,
                            turn=turn,
                            sources=proposal_sources,
                        )
                    else:
                        payload = construction.canonical(
                            stage, payload, env.cards, env.state
                        )
                    emit("canonical", stage=stage, turn=turn, payload=payload)
                    recovery.write_stage(payload)
                    if stage == "PARAM":
                        numeric_sources = proposal_sources
                    emit(
                        "accepted",
                        stage=stage,
                        turn=turn,
                        state=asdict(env.state),
                        **{"recovery_snapshot": recovery.snapshot()},
                    )
                    accepted = True
                    break
                except Exception as e:
                    if isinstance(e, NotDispatched):
                        dispatched -= 1
                        status = "infrastructure"
                        if attempt:
                            error_retries -= bool(last_was_error)
                            continuations -= not last_was_error
                        first_failure = first_failure or {
                            "stage": stage,
                            "turn": turn,
                            "evidence": str(e),
                        }
                        emit("not_dispatched", stage=stage, turn=turn, error=str(e))
                        raise
                    reason = (
                        construction.feedback(e, env)
                        if stage == "PARAM"
                        else feedback(
                            e, stage, previous == str(e), env=env, payload=payload
                        )
                    )
                    previous = str(e)
                    repairs.append(reason)
                    last_was_error = True
                    first_failure = first_failure or {
                        "stage": stage,
                        "turn": turn,
                        "evidence": str(e)[:400],
                    }
                    emit(
                        "rejected",
                        stage=stage,
                        turn=turn,
                        feedback=reason,
                        **{"recovery_snapshot": recovery.snapshot()},
                    )
                    if not isinstance(
                        e,
                        (
                            LibraryError,
                            ValueError,
                            TypeError,
                            KeyError,
                            ZeroDivisionError,
                        ),
                    ):
                        status = "unknown"
                        raise
                    target = upstream(e, env.state, stage)
                    if (
                        target
                        and (not rollback_used)
                        and config.get("max_rollbacks", 1)
                    ):
                        break
            if accepted:
                if stage == "RECALL_FINE" and (not env.state.nodes):
                    status = "unsupported"
                    reason = "All features marked unsupported"
                    recovery.base_unavailable = True
                    env.state.stage = "BUILD"
                    break
                env.advance()
                continue
            if target and (not rollback_used) and config.get("max_rollbacks", 1):
                pending_repairs = [reason]
                rollback_used = True
                env.state.stage = target
                emit("rollback", stage=stage, target=target, evidence=reason)
                continue
            outcome = recovery.recover(stage)
            emit(
                "degradation", stage=stage, outcome=outcome, snapshot=asdict(env.state)
            )
            if outcome["ready"]:
                env.advance()
                continue
            reason = outcome["reason"]
            env.state.stage = "BUILD"
            if not outcome["base_unavailable"]:
                continue
            break
    except Exception as e:
        reason = str(e)
        emit("exception", error=reason)
    result = {
        "prompt_id": case["id"],
        "status": status,
        "build_success": status == "built",
        "stage": env.state.stage,
        "calls": dispatched,
        "known_responses": known,
        "usage": usage,
        "truncation": length,
        "first_failure": first_failure,
        "reason": reason,
        "rollback_used": rollback_used,
        "seconds": time.monotonic() - started,
        "state": asdict(env.state),
        "build_report": build_report,
    }
    result["numeric_sources"] = numeric_sources
    result.update(
        degradation_policy="delete-default",
        degradation=recovery.summary(),
        clean_build=status == "built" and (not recovery.summary()["degraded"]),
        error_retries=error_retries,
        continuations=continuations,
        entered_build=entered_build,
        deletion_rebuilds=deletion_rebuilds,
        model_decisions=model_decisions,
        decision_metric="submitted non-null leaf decisions, including retries; excludes IDs, quoted text and provenance metadata",
    )
    emit("terminal", result=result)
    log.close()
    (root / "result.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return result
