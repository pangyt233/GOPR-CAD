"""Command-line entry points for CAD generation, graph compilation and evaluation."""

import argparse
import json
from pathlib import Path
import shutil

from . import __version__


def generate(args):
    from transformers import AutoTokenizer
    from .agent.controller import run_case
    from .agent.vllm_uds import UDSClient

    prompt = args.prompt.read_text(encoding="utf-8").strip()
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


def run_benchmark_cases(
    prompts_path: Path,
    output_dir: Path,
    config: dict,
    tokenizer,
    client,
    *,
    manifest: Path | None = None,
    case_ids: list[str] | None = None,
    limit: int | None = None,
    resume: bool = False,
    cards=None,
) -> dict:
    from .agent.cards import Cards
    from .agent.controller import run_case
    from .benchmark.scoring import score as evaluate

    rows = []
    for line in prompts_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        case_id = item.get("prompt_id") or item.get("id")
        prompt = (item.get("prompt") or "").strip()
        if not isinstance(case_id, str) or not case_id or not prompt:
            raise ValueError(f"Invalid benchmark prompt record in {prompts_path}")
        rows.append({"id": case_id, "prompt": prompt})

    if case_ids:
        wanted = set(case_ids)
        present = {row["id"] for row in rows}
        missing = [cid for cid in case_ids if cid not in present]
        if missing:
            raise ValueError(f"Unknown case ID(s): {', '.join(missing)}")
        rows = [row for row in rows if row["id"] in wanted]
    if limit is not None:
        if limit <= 0:
            raise ValueError("--limit must be a positive integer")
        rows = rows[:limit]
    if not rows:
        raise ValueError("No benchmark prompts selected")

    output_dir = Path(output_dir)
    runs_dir = output_dir / "runs"
    steps_dir = output_dir / "steps"
    runs_dir.mkdir(parents=True, exist_ok=True)
    steps_dir.mkdir(parents=True, exist_ok=True)
    cad_lock = config.get("cad_lock") or (output_dir / "build.lock")
    shared_cards = cards or Cards()

    per_case = []
    for row in rows:
        case_id = row["id"]
        run_dir = runs_dir / case_id
        result_file = run_dir / "result.json"
        if resume and result_file.is_file():
            result = json.loads(result_file.read_text(encoding="utf-8"))
            resumed = True
        else:
            if run_dir.exists():
                if not resume:
                    raise FileExistsError(
                        f"Run directory already exists: {run_dir} (pass --resume to reuse completed runs)"
                    )
                shutil.rmtree(run_dir)
            result = run_case(
                row,
                {**config, "cad_lock": cad_lock},
                tokenizer,
                client,
                run_dir,
                cards=shared_cards,
            )
            resumed = False

        dst_step = None
        if result.get("build_success"):
            src_step_str = (result.get("build_report") or {}).get("step_path")
            if src_step_str:
                src_step = Path(src_step_str)
                if src_step.is_file():
                    dst_dir = steps_dir / case_id
                    dst_dir.mkdir(parents=True, exist_ok=True)
                    dst_step = dst_dir / "model.step"
                    if not dst_step.is_file() or not resumed:
                        shutil.copy2(src_step, dst_step)
                        src_meta = src_step.with_name("model.metadata.json")
                        if src_meta.is_file():
                            shutil.copy2(src_meta, dst_dir / "model.metadata.json")

        entry = {
            "id": case_id,
            "status": result.get("status"),
            "build_success": bool(result.get("build_success")),
            "calls": result.get("calls", 0),
            "usage": result.get("usage", {}),
            "resumed": resumed,
        }
        if dst_step is not None:
            entry["step_path"] = str(dst_step)
        elif not entry["build_success"]:
            entry["reason"] = result.get("reason", "")
        per_case.append(entry)

    summary = {
        "cases": len(per_case),
        "built": sum(item["build_success"] for item in per_case),
        "failed": sum(not item["build_success"] for item in per_case),
        "steps_dir": str(steps_dir),
        "summary_path": str(output_dir / "summary.json"),
        "per_case": per_case,
    }
    if manifest is not None:
        scores = evaluate(manifest, steps_dir)
        scores_path = output_dir / "scores.json"
        scores_path.write_text(
            json.dumps(scores, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        summary["scores_path"] = str(scores_path)
        summary["scores"] = {
            key: scores[key]
            for key in (
                "cases",
                "step_files",
                "step_percent",
                "valid_breps",
                "all_facts_pass",
                "facts_passed",
                "facts_total",
                "structural_fidelity_percent",
                "structural_yield_percent",
            )
        }
    (output_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def run_benchmark(args):
    from transformers import AutoTokenizer
    from .agent.vllm_uds import UDSClient

    tokenizer = AutoTokenizer.from_pretrained(args.tokenizer or args.model)
    client = UDSClient(args.socket, tokenizer)
    config = {
        "model": args.model,
        "seed": args.seed,
        "cad_lock": args.output / "build.lock",
    }
    try:
        summary = run_benchmark_cases(
            args.prompts,
            args.output,
            config,
            tokenizer,
            client,
            manifest=args.manifest,
            case_ids=args.case_ids,
            limit=args.limit,
            resume=args.resume,
        )
    finally:
        client.close()
    printed = {k: v for k, v in summary.items() if k != "per_case"}
    print(json.dumps(printed, indent=2))
    return 0 if summary["failed"] == 0 else 1


def build(args):
    from .agent.runtime import build as compile_graph
    from .oplib.graph import parse
    from .oplib.spec import load_library

    library = load_library()
    graph = parse(json.loads(args.graph.read_text(encoding="utf-8")), library)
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


def _load_checks(checks_path: Path, step_path: Path, case_id: str | None = None):
    text = checks_path.read_text(encoding="utf-8")
    rows = None
    try:
        spec = json.loads(text)
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in text.splitlines() if line.strip()]
        if not rows:
            raise ValueError(f"No check records found in {checks_path}") from None
    else:
        if isinstance(spec, dict):
            if case_id is not None and spec.get("id") not in (None, case_id):
                raise ValueError(f"Case ID {case_id!r} not found in {checks_path}")
            return spec["checks"]
        if isinstance(spec, list):
            if not spec or not (isinstance(spec[0], dict) and "checks" in spec[0]):
                if case_id is not None:
                    raise ValueError(
                        "--id requires a manifest containing case records with 'id' and 'checks'"
                    )
                return spec
            rows = spec
        else:
            raise ValueError(f"Unsupported check specification in {checks_path}")

    if case_id is not None:
        matches = [row for row in rows if row.get("id") == case_id]
        if len(matches) != 1:
            raise ValueError(f"Case ID {case_id!r} not found in {checks_path}")
        return matches[0]["checks"]
    if len(rows) == 1:
        return rows[0]["checks"]

    resolved = step_path.resolve()
    parent_name = resolved.parent.name
    rel_step = f"{parent_name}/{resolved.name}"
    matches = [
        row
        for row in rows
        if row.get("id") == parent_name or row.get("step") == rel_step
    ]
    if len(matches) == 1:
        return matches[0]["checks"]
    raise ValueError("Multiple manifest cases found; pass --id <case_id> to select one")


def inspect_dimensions(args):
    from .benchmark.checks import inspect_step

    checks = _load_checks(args.checks, args.step, case_id=args.case_id)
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
    parser.add_argument(
        "-V", "--version", action="version", version=f"%(prog)s {__version__}"
    )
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
        "run-benchmark",
        help="Generate STEP models over a JSONL prompt split and optionally score them",
    )
    p.add_argument("prompts", type=Path, help="JSONL file with prompt_id and prompt")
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
    p.add_argument(
        "--manifest",
        type=Path,
        help="Optional scoring manifest JSONL to evaluate generated STEP files",
    )
    p.add_argument(
        "--id",
        dest="case_ids",
        action="append",
        help="Run only the specified prompt_id (may be repeated)",
    )
    p.add_argument("--limit", type=int, help="Run only the first N selected prompts")
    p.add_argument(
        "--resume",
        action="store_true",
        help="Reuse completed runs that already have result.json",
    )
    p.set_defaults(run=run_benchmark)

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
    p.add_argument(
        "--id",
        dest="case_id",
        help="Case ID when inspecting against a multi-case JSONL manifest",
    )
    p.set_defaults(run=inspect_dimensions)

    args = parser.parse_args()
    return args.run(args)


if __name__ == "__main__":
    raise SystemExit(main())
