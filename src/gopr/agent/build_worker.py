"""Run unchanged native CAD in a disposable process, under the caller's CAD lock."""

import json
import os
from pathlib import Path
import subprocess
import sys
import ast


class NativeBuildFailure(RuntimeError):
    """Native outcome is unconfirmed; do not turn it into a model repair."""


def build_isolated(graph, library, directory, *, graph_feedback=False):
    output = Path(directory).absolute()
    source = output.with_suffix(".input.json")
    try:
        if output.exists():
            raise NativeBuildFailure("native output already exists; no retry")
        with source.open("x", encoding="utf-8") as stream:
            json.dump(graph.data(), stream, ensure_ascii=False, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        with output.with_suffix(".worker.log").open("x", encoding="utf-8") as log:
            command = [
                sys.executable,
                "-X",
                "faulthandler",
                "-m",
                "gopr.agent.build_worker",
                str(source),
                str(output),
                str(Path(library.root).absolute()),
            ]
            if graph_feedback:
                command.append("--public-node-context")
            completed = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT)
        if completed.returncode:
            raise NativeBuildFailure(
                f"native child exit {completed.returncode}; result unconfirmed, no retry; see {log.name}"
            )
        report = json.loads((output / "report.json").read_text(encoding="utf-8"))
        if (
            not isinstance(report, dict)
            or not isinstance(report.get("ok"), bool)
            or report.get("geometry_profile") != "structural"
            or not report.get("graph_sha256")
        ):
            raise NativeBuildFailure("missing/malformed native report; no retry")
        if report["ok"] and (
            not report.get("roundtrip_success") or not report.get("step_sha256")
        ):
            raise NativeBuildFailure("incomplete native success receipt; no retry")
        if graph_feedback:
            locus = json.loads(
                (output / "public_execution_locus.json").read_text(encoding="utf-8")
            )
            if not isinstance(locus, dict) or locus.get("node") not in (
                None,
                *graph.features,
            ):
                raise NativeBuildFailure("malformed public execution locus; no retry")
            report["public_execution_locus"] = locus
        return report
    except NativeBuildFailure:
        raise
    except Exception as error:
        raise NativeBuildFailure(
            f"native transport/persistence failure: {error}; no retry"
        ) from error


def _execution_locus(error, graph):
    """Identify the actual failed native loop item, not a guessed causal owner.

    Only the authoritative execute loop and its Feature object identity qualify.
    No locals, source code, traceback text, geometry or private data are exposed.
    Failures after that loop have no execution-node attribution.
    """
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        tb = error.__traceback__
        while tb is not None:
            frame = tb.tb_frame
            entry = (frame.f_globals.get("__name__"), frame.f_code.co_name)
            if entry in (
                ("gopr.oplib.build", "execute"),
                ("gopr.agent.structural", "execute_structural"),
            ):
                local = frame.f_locals
                feature = local.get("feature")
                name = local.get("name")
                native = local.get("graph")
                if (
                    name in graph.features
                    and native is not None
                    and native.features.get(name) is feature
                ):
                    source = ast.parse(
                        Path(frame.f_code.co_filename).read_text(encoding="utf-8")
                    )
                    function = next(
                        (
                            n
                            for n in source.body
                            if isinstance(n, ast.FunctionDef)
                            and n.name == frame.f_code.co_name
                        ),
                        None,
                    )
                    loops = (
                        [
                            n
                            for n in function.body
                            if isinstance(n, ast.For)
                            and isinstance(n.iter, ast.Attribute)
                            and n.iter.attr == "order"
                            and isinstance(n.iter.value, ast.Name)
                            and n.iter.value.id == "graph"
                        ]
                        if function
                        else []
                    )
                    if any(n.lineno <= tb.tb_lineno <= n.end_lineno for n in loops):
                        return {
                            "node": name,
                            "op": feature.op,
                            "basis": "actual native execute-loop Feature identity; location only",
                        }
            tb = tb.tb_next
        error = error.__cause__ or error.__context__
    return {"node": None, "basis": "no verified native execute-loop location"}


def main():
    from gopr.oplib.graph import parse
    from gopr.oplib.spec import load_library
    from . import runtime

    source, output, root, *flags = sys.argv[1:]
    if flags not in ([], ["--public-node-context"]):
        raise ValueError("unknown native worker flag")
    library = load_library(root)
    graph = parse(json.loads(Path(source).read_text(encoding="utf-8")), library)
    if not flags:
        runtime.build(graph, library, output, geometry_profile="structural")
        return
    original = runtime._diagnostic_trace
    captured = {}

    def diagnostic(error):
        if not captured:
            captured.update(_execution_locus(error, graph))
        return original(error)

    runtime._diagnostic_trace = diagnostic
    try:
        runtime.build(graph, library, output, geometry_profile="structural")
    finally:
        runtime._diagnostic_trace = original
    with (Path(output) / "public_execution_locus.json").open(
        "x", encoding="utf-8"
    ) as stream:
        json.dump(captured or {"node": None, "basis": "no native failure"}, stream)
        stream.flush()
        os.fsync(stream.fileno())


if __name__ == "__main__":
    main()
