# Testing Guide

Walk through graph compilation, STEP round-trip inspection, and fact-level scoring on a cylindrical spacer, then run the 20-operator catalog and recorded controller replay tests. Steps 1–3 exercise the deterministic CAD compiler, replay fixtures, and scorer offline without model weights; Step 4 covers end-to-end LLM generation and benchmark evaluation with vLLM.

## 1. Install the package

Run from the repository root (shown below with `uv` on macOS or Linux; standard `python3.10 -m venv` + `pip` works identically):

```sh
uv venv --python 3.10 .venv
source .venv/bin/activate
uv pip install '.[test]'
gopr --version
gopr --help
```

`gopr --help` lists `build`, `generate`, `run-benchmark`, `score`, and `inspect`. If you modify files under `src/`, reinstall the package with `uv pip install --reinstall-package gopr-cad '.[test]'` so subprocess CLI tests pick up your edits. To reproduce the exact dependency versions used in our release tests, install from `requirements-lock.txt` first (`uv pip install -r requirements-lock.txt && uv pip install --no-deps '.[test]'`).

## 2. Build, inspect, and score the spacer example

Create a fresh output directory in the same shell so artifacts from multiple runs remain isolated:

```sh
mkdir -p outputs
review=$(mktemp -d outputs/review.XXXXXX)
gopr build examples/spacer/graph.json --output "$review/spacer"
gopr inspect "$review/spacer/model.step" examples/spacer/manifest.jsonl
gopr score examples/spacer/manifest.jsonl --steps "$review"
```

When inspecting a STEP file against a multi-case manifest such as `benchmark/manifests/dev.jsonl`, either store the file at `<dir>/<prompt_id>/model.step` or pass `--id <prompt_id>` explicitly.

| Check | Expected outcome |
| --- | --- |
| Build & round-trip | `ok` and `roundtrip_success` are both `true`; the output directory contains `model.step`, `graph.json`, `model.metadata.json`, and `report.json` |
| Geometry inspection | `valid` is `true`; the solid check, through-bore check, and outer-cylinder check all pass |
| Fact-level scoring | `valid_breps = 1`, `facts_passed = facts_total = 3`, `all_facts_pass = 1`, and both Structural Fidelity and Structural Yield equal `100.0` |
| Manual CAD check | Open `model.step` in a CAD viewer and verify a 30 mm outer diameter, 12 mm through-bore diameter, and 12 mm axial length |

Compare [`examples/spacer/graph.json`](examples/spacer/graph.json) with [`examples/spacer/manifest.jsonl`](examples/spacer/manifest.jsonl) to trace how each operation parameter maps to a B-rep check.

## 3. Run the full operator catalog and controller test suite

```sh
python -m pytest -q
```

Expected output: **28 passed**. You can select individual tests with `-k`, for example `python -m pytest -v -k test_agent_parameter_binding`.

| Test function | Cases | What is verified |
| --- | ---: | --- |
| `test_catalog_matches_examples` | 1 | Agent card catalog matches the 20 operator example graphs one-to-one |
| `test_operation_step_roundtrip` | 20 | Every operator example compiles, exports to STEP, reimports cleanly, and passes native/STEP comparison |
| `test_agent_parameter_binding` | 3 | `gear`, `spring`, and `profile` progress from `DESIGN` through `PARAM` slot binding and graph compilation |
| `test_published_demo_actions` | 1 | Recorded flange-coupling trajectory replays through the controller, verifying three rejected writes, repair feedback, and the final graph SHA-256 |
| `test_spacer` | 1 | Scores valid, missing, and corrupt STEP submissions (3/9 passed facts, 100% Fidelity, 33.33% Yield) and verifies unmeasured vs. failed predicates |
| `test_cli_version_and_multiline_inspect` | 1 | Checks `gopr --version` and `gopr inspect` auto-matching / `--id` selection on multi-line JSONL manifests |
| `test_run_benchmark_batch_and_resume` | 1 | Exercises batch benchmark execution, `steps/<id>/model.step` export, `--resume` reuse, and integrated manifest scoring |

To retain intermediate controller artifacts from the flange-coupling replay:

```sh
replay=$(mktemp -d "$review/flange-replay.XXXXXX")
python -m pytest -q -k test_published_demo_actions --basetemp "$replay"
find "$replay" -name trace.jsonl -o -name result.json -o -name model.step
```

Inspect `trace.jsonl` to review rejected writes, structured repair feedback, and subsequent stage transitions alongside [`examples/flange_coupling/actions.json`](examples/flange_coupling/actions.json).

## 4. End-to-end LLM generation and benchmark evaluation

Full text-to-CAD generation serves Qwen3.5-9B over a vLLM Unix domain socket on CUDA GPUs (benchmark experiments in the paper were conducted on a 6× NVIDIA H100 server; a single GPU suffices to serve Qwen3.5-9B). Follow [Generate from text](README.md#generate-from-text) to launch `vllm serve`, then run either a single prompt with `gopr generate` or a full split with `gopr run-benchmark`:

```sh
gopr run-benchmark benchmark/dev.jsonl --socket "$PWD/outputs/model.sock" \
  --output outputs/dev_run --manifest benchmark/manifests/dev.jsonl --resume
```

Verify that each case directory under `outputs/dev_run/runs/<prompt_id>/` contains `trace.jsonl` and `result.json`, exported STEP solids appear under `outputs/dev_run/steps/<prompt_id>/model.step`, and aggregate metrics are written to `outputs/dev_run/scores.json`.

## Mechanical training and evaluation data

The [mechanical collection](benchmark/mechanical/) uses the same installed commands. First check its published hashes, 810 unique design IDs, split memberships, 430 admitted SFT designs and fixed scoring registration:

```sh
python -m pytest tests/test_mechanical.py -q
```

Score an empty submission directory to verify that missing parts remain in the denominator:

```sh
mkdir -p outputs/mechanical_empty
gopr score benchmark/mechanical/manifests/test.jsonl \
  --steps outputs/mechanical_empty > outputs/mechanical_empty_scores.json
```

Expected: 100 cases, zero valid B-reps, zero passed facts, 378 total facts, and 0% Structural Yield. To inspect an existing prediction, pass its STEP path and the corresponding manifest row ID to `gopr inspect`. To generate predictions, follow the collection's `gopr run-benchmark` example. Generation requires a running model service; the data-integrity and scoring tests do not make model calls.
