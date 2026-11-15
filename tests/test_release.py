"""Exercise the installed controller, CAD resources, STEP export and structural scoring."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from gopr import __version__
from gopr.agent.cards import Cards
from gopr.agent.controller import run_case
from gopr.benchmark.scoring import score
from gopr.cli import run_benchmark_cases

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def command(*arguments):
    result = subprocess.run(
        [sys.executable, "-m", "gopr.cli", *map(str, arguments)],
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


def test_spacer(tmp_path):
    example = EXAMPLES / "spacer"
    result = command("build", example / "graph.json", "--output", tmp_path / "spacer")
    assert result["roundtrip_success"]
    manifest = example / "manifest.jsonl"
    measured = command("inspect", result["step_path"], manifest)
    assert measured["valid"] and all(row["ok"] for row in measured["checks"])
    row = json.loads(manifest.read_text(encoding="utf-8"))
    missing = dict(row, id="missing", step="missing.step")
    broken = dict(row, id="broken", step="broken.step")
    (tmp_path / "broken.step").write_text("invalid", encoding="utf-8")
    cohort = tmp_path / "cases.jsonl"
    cohort.write_text(
        "\n".join(map(json.dumps, (row, missing, broken))), encoding="utf-8"
    )
    scores = score(cohort, tmp_path)
    assert (scores["step_files"], scores["valid_breps"], scores["all_facts_pass"]) == (
        2,
        1,
        1,
    )
    assert (scores["facts_passed"], scores["facts_total"]) == (3, 9)
    assert scores["structural_fidelity_percent"] == 100
    assert scores["structural_yield_percent"] == pytest.approx(100 / 3)
    assert len(scores["groups"]) == 8 and scores["groups"]["Size"]["total"] == 9

    # Exact tooth geometry is unmeasured. A measured failure still decides its fact.
    row["checks"].extend(
        [
            {
                "id": "exact",
                "pred": "thread",
                "role": "fact",
                "facts": ["length", "hand"],
            },
            {
                "id": "wrong_size",
                "pred": "cyl",
                "args": {"d": 1000},
                "role": "fact",
                "facts": ["length"],
            },
            {
                "id": "diagnostic",
                "pred": "cyl",
                "args": {"d": 1000},
                "role": "diagnostic",
                "facts": ["diameter"],
            },
        ]
    )
    row["scored_facts"] = ["diameter", "length", "hand"]
    cohort.write_text(json.dumps(row), encoding="utf-8")
    scored = score(cohort, tmp_path)
    assert [f["ok"] for f in scored["per_case"][0]["facts"]] == [True, False, None]
    assert scored["facts_passed"] == 1 and scored["all_facts_pass"] == 0


def test_cli_version_and_multiline_inspect(tmp_path):
    version_out = subprocess.run(
        [sys.executable, "-m", "gopr.cli", "--version"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert __version__ in version_out.stdout

    example = EXAMPLES / "spacer"
    built = command("build", example / "graph.json", "--output", tmp_path / "spacer")
    row = json.loads((example / "manifest.jsonl").read_text(encoding="utf-8"))
    other = dict(row, id="other_part", step="other_part/model.step")
    multiline = tmp_path / "multi.jsonl"
    multiline.write_text(
        "\n".join((json.dumps(other), json.dumps(row))) + "\n",
        encoding="utf-8",
    )

    # Auto-matches case ID from <dir>/<id>/model.step layout.
    auto_measured = command("inspect", built["step_path"], multiline)
    assert auto_measured["valid"] and all(c["ok"] for c in auto_measured["checks"])

    # Explicit --id works regardless of the STEP file's parent directory name.
    flat_step = tmp_path / "standalone.step"
    flat_step.write_bytes(Path(built["step_path"]).read_bytes())
    by_id = command("inspect", flat_step, multiline, "--id", "spacer")
    assert by_id["valid"] and all(c["ok"] for c in by_id["checks"])

    ambiguous = subprocess.run(
        [sys.executable, "-m", "gopr.cli", "inspect", str(flat_step), str(multiline)],
        capture_output=True,
        text=True,
    )
    assert ambiguous.returncode != 0
    assert "--id" in ambiguous.stderr


OP_GRAPHS = sorted((EXAMPLES / "operations").glob("*.json"))


def test_catalog_matches_examples():
    assert len(OP_GRAPHS) == 20
    cards = Cards()
    assert set(cards.index()) == {path.stem for path in OP_GRAPHS}


@pytest.mark.parametrize("path", OP_GRAPHS, ids=lambda p: p.stem)
def test_operation_step_roundtrip(path, tmp_path):
    assert command("build", path, "--output", tmp_path / path.stem)["roundtrip_success"]


@pytest.mark.parametrize(
    "op,variant,values",
    [
        ("gear", {}, {"module": 2, "tooth_count": 24, "face_width": 12}),
        (
            "spring",
            {"ends": "open", "diameter": {"mean_d": None}},
            {
                "wire_d": 2.5,
                "diameter.mean_d": 20,
                "free_length": 40,
                "active_coils": 6,
            },
        ),
        (
            "profile",
            {"shape": {"section": {"channel": {}}}},
            {
                "thickness": 60,
                "shape.section.channel.width": 40,
                "shape.section.channel.height": 30,
                "shape.section.channel.web": 4,
                "shape.section.channel.flange": 4,
            },
        ),
    ],
)
def test_agent_parameter_binding(op, variant, values):
    from gopr.agent.bindings import write_canonical
    from gopr.agent.interface import canonical
    from gopr.agent.parameters import components, convert, slots
    from gopr.agent.plan import PlanEnvironment

    env = PlanEnvironment(f"Build a {op}.", Cards())
    for payload in [
        {"features": [{"id": "D1", "term": op, "shape": "body", "ledger": []}]},
        {"D1": [op]},
        {"nodes": [dict(id="N1", op=op, implements=["D1"], **variant)]},
        {"edges": [{"node": "N1", "relation": "base"}]},
    ]:
        write_canonical(env, canonical(env.state.stage, payload, env.cards, env.state))
        env.advance()
    assert op in components(env)["cards"]
    bindings = {"N1." + key: value for key, value in values.items()}
    assert bindings.keys() <= slots(env).keys()
    converted, _ = convert(
        {"values": bindings, "why": "Specified in the example."}, env
    )
    write_canonical(env, converted)
    env.advance()
    graph, _ = env.compile()
    assert graph.features["N1"].op == op


def test_published_demo_actions(tmp_path):
    fixture = json.loads(
        (EXAMPLES / "flange_coupling" / "actions.json").read_text(encoding="utf-8")
    )
    actions = iter(fixture["actions"])

    class TokenizerStub:
        # Replay validates stage transitions and geometry without model weights.
        def apply_chat_template(self, *args, **kwargs):
            return [1]

    def recorded_reply(request):
        action = next(actions)
        return {"final": json.dumps({"tool": "write", "arguments": action["write"]})}

    output = tmp_path / "flange"
    config = {"model": "replay", "seed": 20260927, "cad_lock": tmp_path / "build.lock"}
    result = run_case(
        {"id": "flange", "prompt": fixture["prompt"]},
        config,
        TokenizerStub(),
        recorded_reply,
        output,
    )
    assert result["build_success"], result["reason"]
    assert result["build_report"]["graph_sha256"] == fixture["expected_graph_sha256"]
    trace = [
        json.loads(row)
        for row in (output / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert [e["stage"] for e in trace if e["kind"] == "request"] == [
        a["stage"] for a in fixture["actions"]
    ]
    assert sum(e["kind"] == "rejected" for e in trace) == 3


def test_run_benchmark_batch_and_resume(tmp_path):
    fixture = json.loads(
        (EXAMPLES / "flange_coupling" / "actions.json").read_text(encoding="utf-8")
    )
    prompts_file = tmp_path / "prompts.jsonl"
    prompts_file.write_text(
        json.dumps({"prompt_id": "flange", "prompt": fixture["prompt"]}) + "\n",
        encoding="utf-8",
    )
    manifest_file = tmp_path / "manifest.jsonl"
    manifest_file.write_text(
        json.dumps(
            {
                "id": "flange",
                "step": "flange/model.step",
                "scored_facts": ["f_solid"],
                "checks": [
                    {"id": "c0", "pred": "solid", "role": "fact", "facts": ["f_solid"]}
                ],
            }
        )
        + "\n",
        encoding="utf-8",
    )

    class TokenizerStub:
        def apply_chat_template(self, *args, **kwargs):
            return [1]

    actions = iter(fixture["actions"])
    dispatched = 0

    def recorded_reply(request):
        nonlocal dispatched
        dispatched += 1
        action = next(actions)
        return {"final": json.dumps({"tool": "write", "arguments": action["write"]})}

    out_dir = tmp_path / "bench_out"
    config = {"model": "replay", "seed": 20260927}
    summary = run_benchmark_cases(
        prompts_file,
        out_dir,
        config,
        TokenizerStub(),
        recorded_reply,
        manifest=manifest_file,
    )
    assert summary["cases"] == 1 and summary["built"] == 1 and summary["failed"] == 0
    assert (out_dir / "steps" / "flange" / "model.step").is_file()
    assert summary["scores"]["all_facts_pass"] == 1
    first_calls = dispatched
    assert first_calls > 0

    resumed = run_benchmark_cases(
        prompts_file,
        out_dir,
        config,
        TokenizerStub(),
        recorded_reply,
        manifest=manifest_file,
        resume=True,
    )
    assert resumed["per_case"][0]["resumed"] is True
    assert dispatched == first_calls
