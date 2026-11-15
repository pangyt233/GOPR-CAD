"""Native oplib execution boundary and conservative host-end modifier ordering (R7).

Importing this module or calling reorder_r7 does not import CAD. Rule R7 orders
proven same-feature cylindrical axial end chamfers/fillets ahead of threads
using declared port geometry. Unsupported geometry, copied instances, and
explicit thread-produced ports retain their native order.
"""

from __future__ import annotations

from copy import deepcopy
import errno
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import traceback

from ..oplib.errors import LibraryError
from ..oplib.graph import PartGraph, Reference, parse, references


_TOL = 1e-9


def _scalar(value, params):
    if isinstance(value, str):
        value = params.get(value)
    return (
        float(value)
        if isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        else None
    )


def _vector(value, params):
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        return None
    values = tuple(_scalar(item, params) for item in value)
    return values if all(item is not None for item in values) else None


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def _unit(vector):
    if vector is None:
        return None
    length = math.sqrt(_dot(vector, vector))
    return tuple(x / length for x in vector) if length > _TOL else None


def _port(ref, graph, library):
    return library.ops[graph.features[ref.node].op].port(
        ref.port, f"features.{ref.node}.ports.{ref.port}"
    )


def _replicated(feature, library):
    return any(
        library.relations[name].category == "replication"
        for relation in feature.relations
        for name in relation
    )


def _cylinder(ref, graph, library):
    host = graph.features[ref.node]
    if ref.instance not in (None, 0) or _replicated(host, library):
        return None
    port = _port(ref, graph, library)
    if (
        port.get("type") != "cylface"
        or port.get("role") != "surface"
        or port.get("when")
    ):
        return None
    geometry = port.get("geometry", {})
    origin = _vector(geometry.get("origin"), host.params)
    axis = _unit(_vector(geometry.get("direction"), host.params))
    interval = geometry.get("interval")
    if (
        origin is None
        or axis is None
        or not isinstance(interval, (list, tuple))
        or len(interval) != 2
    ):
        return None
    lo, hi = (_scalar(value, host.params) for value in interval)
    if lo is None or hi is None or hi - lo <= _TOL:
        return None
    return origin, axis, lo, hi


def _endpoint(ref, host_ref, cylinder, graph, library, *, allow_axis=False):
    if ref.node != host_ref.node or ref.instance not in (None, 0):
        return None
    port = _port(ref, graph, library)
    allowed = (
        (("plane", "surface"), ("axis", "axis"))
        if allow_axis
        else (("plane", "surface"),)
    )
    if (port.get("type"), port.get("role")) not in allowed or port.get("when"):
        return None
    params = graph.features[ref.node].params
    geometry = port.get("geometry", {})
    origin = _vector(geometry.get("origin"), params)
    direction = _unit(
        _vector(
            geometry.get("normal" if port["type"] == "plane" else "direction"), params
        )
    )
    if origin is None or direction is None:
        return None
    center, axis, lo, hi = cylinder
    delta = _sub(origin, center)
    station = _dot(delta, axis)
    radial = _sub(delta, tuple(station * value for value in axis))
    if (
        abs(abs(_dot(axis, direction)) - 1) > _TOL
        or math.sqrt(_dot(radial, radial)) > _TOL
    ):
        return None
    for end in (lo, hi):
        if abs(station - end) <= _TOL:
            return end
    return None


def _thread_span(thread, placement, host_ref, cylinder, graph, library):
    if _replicated(thread, library):
        return None
    station = placement.get("station")
    lo, hi = cylinder[2:]
    if station == "middle":
        start = (lo + hi) / 2
    elif isinstance(station, dict):
        ref = Reference.parse(
            station["from"], f"features.{thread.id}.relations.on_surface.station.from"
        )
        end = _endpoint(ref, host_ref, cylinder, graph, library, allow_axis=True)
        distance = _scalar(station.get("distance"), {})
        if end is None or distance is None:
            return None
        start = lo + distance if abs(end - lo) <= _TOL else hi - distance
    else:
        return None
    length = _scalar(thread.params.get("length"), {})
    return (start, start + length) if length is not None else None


def _expanded(selectors, graph, library):
    """Expand named public definitions for proof only; graph selectors are untouched."""
    result = []
    for selector in selectors:
        item = {"named": selector} if isinstance(selector, str) else selector
        if "named" not in item:
            result.append(item)
            continue
        ref = Reference.parse(item["named"], "r7.named")
        definition = _port(ref, graph, library)
        if definition.get("role") != "edges":
            return None

        def expand(value):
            if isinstance(value, str) and value.startswith("self."):
                instance = "" if ref.instance is None else f"[{ref.instance}]"
                return f"{ref.node}{instance}." + value[5:]
            if isinstance(value, list):
                return [expand(child) for child in value]
            return value

        for entry in definition.get("selectors", ()):
            if (
                not isinstance(entry, dict)
                or len(entry) != 1
                or set(entry) - {"boundary", "between"}
            ):
                return None
            result.append({key: expand(value) for key, value in entry.items()})
    return result or None


def _end_edges(selectors, host_ref, cylinder, span, graph, library, *, boundary_safe):
    expanded = _expanded(selectors, graph, library)
    if expanded is None:
        return False
    for selector in expanded:
        if "between" in selector:
            pair = [
                Reference.parse(value, "r7.between") for value in selector["between"]
            ]
            walls = [
                ref
                for ref in pair
                if ref.node == host_ref.node
                and ref.port == host_ref.port
                and ref.instance in (None, 0)
            ]
            if len(walls) != 1:
                return False
            plane = next(ref for ref in pair if ref is not walls[0])
        elif "boundary" in selector and boundary_safe:
            plane = Reference.parse(selector["boundary"], "r7.boundary")
        else:
            return False
        at = _endpoint(plane, host_ref, cylinder, graph, library)
        if at is None or not span[0] - _TOL <= at <= span[1] + _TOL:
            return False
    return True


def _parsed(graph, library):
    if not isinstance(graph, PartGraph):
        return parse(deepcopy(graph), library)
    if len(graph.order) != len(graph.features) or set(graph.order) != set(
        graph.features
    ):
        raise LibraryError("graph.order", "each feature exactly once", graph.order)
    data = graph.data()
    data["features"] = {name: data["features"][name] for name in graph.order}
    result = parse(deepcopy(data), library)
    if result.order != graph.order:
        raise LibraryError(
            "graph.order", "a dependency-valid native order", graph.order
        )
    return result


def reorder_r7(graph, library):
    """Return a parsed graph plus applied/not_applied public proof records.

    Only qualifying host-end modifiers move. All other nodes keep their relative
    order; moved modifiers also retain their original mutual order. Their params,
    relations, selector strings and dependency lists remain unchanged after parse.
    Unsupported proofs leave native legality to execute. A proven move that would
    cross its own dependency fails explicitly rather than rewriting a reference.
    """
    graph = _parsed(graph, library)
    positions = {name: index for index, name in enumerate(graph.order)}
    constraints, reasons = {}, []
    threads = [feature for feature in graph.features.values() if feature.op == "thread"]
    for name in graph.order:
        modifier = graph.features[name]
        if modifier.op not in ("chamfer", "fillet"):
            continue
        target = next(
            relation["edges"] for relation in modifier.relations if "edges" in relation
        )
        selectors = target["selectors"]
        refs = [
            ref
            for _, ref, _, _ in references(
                selectors,
                library.relations["edges"].params["selectors"],
                f"features.{name}.relations.edges.selectors",
            )
        ]
        for thread in threads:
            placement = next(
                (rel["on_surface"] for rel in thread.relations if "on_surface" in rel),
                None,
            )
            if placement is None:
                continue
            host_ref = Reference.parse(
                placement["face"], f"features.{thread.id}.relations.on_surface.face"
            )
            if not any(ref.node in (thread.id, host_ref.node) for ref in refs):
                continue
            record = {
                "rule": "R7",
                "feature": name,
                "thread": thread.id,
                "path": f"features.{name}.relations.edges",
                "status": "not_applied",
            }
            if any(ref.node == thread.id for ref in refs):
                record["reason"] = (
                    "explicit thread-produced port dependency preserved; R7 cannot move it or substitute a host port"
                )
                reasons.append(record)
                continue
            if positions[name] < positions[thread.id]:
                record["reason"] = (
                    "modifier already precedes this thread; native order preserved"
                )
                reasons.append(record)
                continue
            cylinder = _cylinder(host_ref, graph, library)
            span = (
                _thread_span(thread, placement, host_ref, cylinder, graph, library)
                if cylinder
                else None
            )
            # A whole plane boundary could include later holes. Admit it only
            # with no other material feature since this host; between is explicit.
            intervening = graph.order[positions[host_ref.node] + 1 : positions[name]]
            boundary_safe = all(node == thread.id for node in intervening)
            if (
                cylinder is None
                or span is None
                or not _end_edges(
                    selectors,
                    host_ref,
                    cylinder,
                    span,
                    graph,
                    library,
                    boundary_safe=boundary_safe,
                )
            ):
                record["reason"] = (
                    "not proven to select only a touched, same-host cylindrical axial end edge; native order preserved"
                )
                reasons.append(record)
                continue
            blocked = [
                dep
                for dep in modifier.dependencies
                if positions[dep] >= positions[thread.id]
            ]
            if blocked:
                raise LibraryError(
                    record["path"],
                    "R7 host-end move with all existing dependencies before the thread; revise the explicit graph",
                    blocked,
                    ["preserve references; resolve the ordering conflict explicitly"],
                )
            constraints.setdefault(name, set()).add(thread.id)
            record.update(
                status="applied",
                reason="public cylindrical host interval and perpendicular end plane prove the targeted end edge",
                host=placement["face"],
            )
            reasons.append(record)
    if not constraints:
        return graph, reasons
    predecessors = {
        name: set(feature.dependencies) for name, feature in graph.features.items()
    }
    stationary = [name for name in graph.order if name not in constraints]
    moved = [name for name in graph.order if name in constraints]
    for sequence in (stationary, moved):
        for left, right in zip(sequence, sequence[1:]):
            predecessors[right].add(left)
    for modifier, targets in constraints.items():
        for thread in targets:
            predecessors[thread].add(modifier)
    pending, ordered = list(graph.order), []
    while pending:
        ready = next(
            (name for name in pending if predecessors[name] <= set(ordered)), None
        )
        if ready is None:
            raise LibraryError(
                "graph.order",
                "R7 order preserving dependencies and other-node relative order",
                pending,
                [
                    "revise conflicting explicit modifier dependencies; no references are changed"
                ],
            )
        pending.remove(ready)
        ordered.append(ready)
    return PartGraph(
        graph.part, {name: graph.features[name] for name in ordered}, tuple(ordered)
    ), reasons


def _diagnostic_trace(error):
    """Save suppressed native contexts too; none of this text is model feedback."""
    seen, chunks = set(), []
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        chunks.extend(
            traceback.format_exception(
                type(error), error, error.__traceback__, chain=False
            )
        )
        error = error.__cause__ or error.__context__
        if error is not None:
            chunks.append("\nUnderlying native/context exception (diagnostics only):\n")
    return "".join(chunks)


def _sync_directory(path):
    if os.name == "nt":
        return
    try:
        descriptor = os.open(path, os.O_RDONLY)
    except OSError as error:
        if error.errno in (
            errno.EINVAL,
            errno.ENOTSUP,
            errno.EOPNOTSUPP,
            errno.EACCES,
            errno.EPERM,
        ):
            return
        raise
    try:
        os.fsync(descriptor)
    except OSError as error:
        if error.errno not in (
            errno.EINVAL,
            errno.EBADF,
            errno.ENOTSUP,
            errno.EOPNOTSUPP,
            errno.EROFS,
        ):
            raise
    finally:
        os.close(descriptor)


def _file_sha256(path):
    digest = sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _save(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, ensure_ascii=False, allow_nan=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    _sync_directory(path.parent)


def build(graph, library, output_dir, *, geometry_profile="exact"):
    """Execute, export, reimport, and compare in the CAD kernel.

    The returned result/raw are native objects, excluded from report.json. An
    execute success followed by export/roundtrip failure remains distinguishable.
    No node is inferred from a generic kernel error. The caller must use a fresh
    directory. Local validation occurs before CAD imports or filesystem writes.
    """
    from .structural import profile

    profile(geometry_profile)
    output = Path(output_dir).expanduser().absolute()
    try:
        if output.exists() and (not output.is_dir() or any(output.iterdir())):
            raise LibraryError(
                "build.output_dir", "a fresh empty output directory", str(output)
            )
        missing = []
        directory = output
        while not directory.exists():
            missing.append(directory)
            directory = directory.parent
        output.mkdir(parents=True, exist_ok=True)
        for directory in missing:
            _sync_directory(directory.parent)
    except LibraryError:
        raise
    except OSError:
        raise LibraryError(
            "build.output_dir",
            "a writable fresh output directory; diagnostics cannot be stored until it is available",
            str(output),
            ["choose a writable new directory"],
        ) from None
    native, raw, ordered, reasons = None, None, None, []
    phase = "graph"
    report = {
        "ok": False,
        "execution_success": False,
        "roundtrip_success": False,
        "prompt_requirements": "NOT_EVALUATED",
        "r7": reasons,
        "geometry_profile": geometry_profile,
    }
    try:
        ordered, reasons = reorder_r7(graph, library)
        report["r7"] = reasons
        graph_path = output / "graph.json"
        _save(graph_path, ordered.data())
        # Bind the receipt to the persisted post-R7 graph and exact STEP bytes.
        report["graph_sha256"] = _file_sha256(graph_path)
        phase = "execute"
        if geometry_profile == "structural":
            from .structural import execute_structural

            native, annotations = execute_structural(ordered, library)
            report["thread_annotations"] = annotations
            report["thread_fidelity"] = "NOT_EVALUATED"
        else:
            from ..oplib.build import execute

            native = execute(ordered, library)
        raw = native.part.shape
        report["execution_success"] = True
        phase = "export"
        import cadquery as cq

        step = output / "model.step"
        cq.exporters.export(raw, str(step), exportType="STEP")
        with step.open("rb") as stream:
            os.fsync(stream.fileno())
        _sync_directory(step.parent)
        report["step_path"] = str(step)
        report["step_sha256"] = _file_sha256(step)
        if geometry_profile == "structural":
            metadata = output / "model.metadata.json"
            _save(
                metadata,
                {
                    "geometry_profile": geometry_profile,
                    "graph_sha256": report["graph_sha256"],
                    "step_sha256": report["step_sha256"],
                    "thread_annotations": annotations,
                    "thread_fidelity": "NOT_EVALUATED",
                },
            )
            report["metadata_sha256"] = _file_sha256(metadata)
        phase = "readback"
        roots = cq.importers.importStep(str(step)).vals()
        if len(roots) != 1:
            raise LibraryError(
                "build.readback",
                "one imported root containing one valid solid",
                {"roots": len(roots)},
            )
        restored = roots[0]
        check = {"valid": bool(restored.isValid()), "solids": len(restored.Solids())}
        report["readback"] = check
        if not check["valid"] or check["solids"] != 1:
            raise LibraryError(
                "build.readback",
                "one valid solid independently read from exported STEP",
                check,
            )
        phase = "roundtrip"
        from ..oplib.compare import compare

        comparison = compare(raw, restored)
        report["comparison"] = comparison
        if not comparison["passed"]:
            raise LibraryError(
                "build.roundtrip",
                "native/STEP geometric agreement within oplib comparison thresholds",
                None,
            )
        report.update(ok=True, roundtrip_success=True)
    except Exception as error:
        diagnostic = output / "native_traceback.txt"
        try:
            with diagnostic.open("x", encoding="utf-8") as stream:
                stream.write(_diagnostic_trace(error))
        except OSError:
            raise LibraryError(
                "build.diagnostics",
                "writable diagnostic storage after a native failure",
                None,
                [
                    "restore output storage before retrying; no native success was certified"
                ],
            ) from None
        if isinstance(error, OSError):
            raise RuntimeError(
                "Native I/O failed; preserve the diagnostic and stop the episode"
            ) from error
        if isinstance(error, LibraryError):
            feedback = {
                "path": error.path,
                "expected": error.expected,
                "options": list(error.options),
            }
            # Retain an explicitly reported public graph reference. Never expose
            # arbitrary actual objects/strings or infer a node from a traceback.
            if ordered is not None:
                try:
                    ref = Reference.parse(error.actual, error.path)
                    if ref.node in ordered.features:
                        library.ops[ordered.features[ref.node].op].port(
                            ref.port, error.path
                        )
                        feedback["reference"] = error.actual
                except LibraryError:
                    pass
            if "EXACT_GEOMETRY_REQUIRED" in str(error.expected):
                feedback["classification"] = "PROFILE_UNSUPPORTED"
        else:
            feedback = {
                "path": f"build.{phase}",
                "expected": "this native phase completes; inspect the saved diagnostic",
                "options": [
                    "review the explicit graph and diagnostic; no failing node was identified"
                ],
            }
        if phase == "execute" and any(
            "thread-produced" in item["reason"] for item in reasons
        ):
            feedback["options"].append(
                "R7 preserved explicit thread-port dependencies and cannot move those modifiers; this is not proof they caused the failure"
            )
        report.update(error=feedback, traceback_path=str(diagnostic))
    try:
        _save(output / "report.json", report)
    except Exception as error:
        # A reporting failure must not accidentally turn into unfiltered model
        # feedback or hide the successfully executed native result as a pass.
        try:
            with (output / "report_traceback.txt").open(
                "x", encoding="utf-8"
            ) as stream:
                stream.write(_diagnostic_trace(error))
        except OSError:
            pass
        raise LibraryError(
            "build.report",
            "a serializable, durable execution report",
            None,
            ["inspect output storage and report_traceback.txt if available"],
        ) from None
    return {**report, "result": native, "raw": raw, "graph": ordered}
