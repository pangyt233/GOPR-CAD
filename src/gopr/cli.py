"""Command-line entry points for CAD generation, graph compilation and evaluation."""

import argparse
import json
from pathlib import Path


def generate(args):
    from transformers import AutoTokenizer
    from .agent.controller import run_case
    from .agent.vllm_uds import UDSClient

    prompt = args.prompt.read_text().strip()
    if not prompt:
        raise ValueError("The prompt file is empty")
    tokenizer = AutoTokenizer.from_pretrained(args.tokenizer or args.model)
    client = UDSClient(args.socket, tokenizer)
    config = {
        "model": args.model,
        "seed": args.seed,
        "cad_lock": args.output / "build.lock",
    }
    try:
        result = run_case(
            {"id": args.prompt.stem, "prompt": prompt},
            config,
            tokenizer,
            client,
            args.output,
        )
    finally:
        client.close()
    summary = {k: result[k] for k in ("status", "calls", "usage")}
    if result["build_success"]:
        summary["step_path"] = result["build_report"]["step_path"]
    else:
        summary["reason"] = result["reason"]
    print(json.dumps(summary, indent=2))
    return 0 if result["build_success"] else 1


def build(args):
    from .agent.runtime import build as compile_graph
    from .oplib.graph import parse
    from .oplib.spec import load_library

    library = load_library()
    graph = parse(json.loads(args.graph.read_text()), library)
    report = compile_graph(graph, library, args.output, geometry_profile=args.geometry)
    print(
        json.dumps(
            {
                k: report.get(k)
                for k in ("ok", "step_path", "roundtrip_success", "error")
            },
            indent=2,
        )
    )
    return 0 if report["ok"] else 1


def score(args):
    from .benchmark.scoring import score as evaluate

    print(json.dumps(evaluate(args.manifest, args.steps), indent=2))
    return 0


def inspect_dimensions(args):
    from .benchmark.checks import inspect_step

    spec = json.loads(args.checks.read_text())
    checks = spec["checks"] if isinstance(spec, dict) else spec
    result = inspect_step(args.step, checks)
    print(json.dumps(result, indent=2))
    return (
        0
        if result["valid"]
        and all(
            row["ok"] is True or row.get("status") == "NOT_EVALUATED"
            for row in result["checks"]
        )
        else 1
    )


def main():
    parser = argparse.ArgumentParser(prog="gopr", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    p = commands.add_parser("build", help="Compile an operation graph to STEP")
    p.add_argument("graph", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--geometry", choices=("structural", "exact"), default="structural")
    p.set_defaults(run=build)
    p = commands.add_parser(
        "generate", help="Construct a graph from one natural-language requirement"
    )
    p.add_argument("prompt", type=Path)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--socket", type=Path, required=True)
    p.add_argument(
        "--model", default="Qwen/Qwen3.5-9B", help="Model name served by vLLM"
    )
    p.add_argument(
        "--tokenizer",
        help="Tokenizer path or ID when it differs from the served model name",
    )
    p.add_argument("--seed", type=int, default=20260927)
    p.set_defaults(run=generate)
    p = commands.add_parser(
        "score", help="Compute STEP rate, Structural Fidelity and Structural Yield"
    )
    p.add_argument("manifest", type=Path)
    p.add_argument("--steps", type=Path, required=True)
    p.set_defaults(run=score)
    p = commands.add_parser(
        "inspect", help="Measure dimensional predicates on one STEP file"
    )
    p.add_argument("step", type=Path)
    p.add_argument("checks", type=Path)
    p.set_defaults(run=inspect_dimensions)
    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
