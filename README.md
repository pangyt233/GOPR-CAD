# GOPR-CAD

**Graph-of-Operations Progressive Reasoning for CAD Generation**  
Yitian Pang, Yifan Li, Xiaowei Yue, and Li Zheng · *Tsinghua University*

[![AAAI 2027](https://img.shields.io/badge/AAAI_2027-Accepted-1F4E79)](https://pangyt233.github.io/GOPR-CAD/) [![arXiv](https://img.shields.io/badge/arXiv-2611.11470-b31b1b)](https://arxiv.org/abs/2611.11470) [![Project Page](https://img.shields.io/badge/Project_Page-Video_%26_Live_Demo-4874CB)](https://pangyt233.github.io/GOPR-CAD/)

[Paper](https://arxiv.org/abs/2611.11470) · [Project Page & Video](https://pangyt233.github.io/GOPR-CAD/) · [Benchmark](benchmark/) · [Quick Start](#build-your-first-part)

> **News:** **GOPR-CAD** has been accepted to **AAAI 2027**! Watch the HD overview video and try the interactive demo on our [Project Page](https://pangyt233.github.io/GOPR-CAD/).

GOPR-CAD turns a written mechanical requirement into a graph of CAD operations, compiles it into a STEP solid and checks the reimported geometry.

[![A flanged part with a central bore, six mounting holes and an annular groove progresses from a written requirement to an operation graph and a STEP solid.](assets/readme/pipeline.png)](assets/readme/pipeline.png?raw=true)

**Design → Recall → Relation → Parameter → Execute** takes the part from feature selection through geometric constraints and dimensions to a compiled solid.

## Experimental results

The paper reports the following results on its original 300-prompt evaluation. STEP, Structural Fidelity (SF) and Structural Yield (SY) are percentages.

| Method | STEP | SF | SY |
| --- | ---: | ---: | ---: |
| GOPR-CAD (ours) | 90.0 | 89.8 | 82.7 |
| Text2CAD | 94.0 | 40.8 | 37.4 |
| Text-to-CadQuery | 79.0 | 39.4 | 32.7 |
| CADFusion | 53.0 | 64.0 | 30.7 |
| NURBGen | 97.3 | 21.8 | 20.8 |
| Qwen3-Coder Direct | 43.7 | 66.9 | 28.4 |
| DeepSeek-V4 Direct | 39.0 | 66.7 | 24.6 |

The expanded **MHCAD** evaluation covers **330 prompts and 1,743 scored facts**, using the released value-level geometry checks. All rows below use this common evaluation set.

| Method | Backbone | Valid / 330 | Passed facts / 1,743 | SF | SY |
| --- | --- | ---: | ---: | ---: | ---: |
| GOPR-CAD (ours) | Qwen3.5-9B | 290 | 615 | 39.9% | 35.3% |
| Direct generation | Qwen3-Coder-30B | 217 | 352 | 31.2% | 20.2% |
| Direct generation | Qwen3.5-9B | 87 | 109 | 24.7% | 6.3% |
| Text2CAD | — | 282 | 5 | 0.3% | 0.3% |
| CADFusion | — | 151 | 0 | 0.0% | 0.0% |

SF measures passed facts among valid solids; SY includes every prompt. The two tables use their stated evaluation populations and check sets. See the [project page](https://pangyt233.github.io/GOPR-CAD/#results) for charts, generated-part comparisons and supplementary experiments.

## Build your first part

Graph compilation and B-rep evaluation run with Python 3.10 on x86-64 Linux and Apple Silicon macOS. On Ubuntu, install the OpenGL runtime packages `libgl1` and `libxrender1`; for setup with `uv`, follow the [testing guide](TESTING.md) (see [`requirements-lock.txt`](requirements-lock.txt) for exact tested package versions). From the repository root, install the package in a virtual environment and build the supplied spacer:

```sh
python3.10 -m venv .venv
. .venv/bin/activate
python -m pip install .
gopr build examples/spacer/graph.json --output outputs/spacer
gopr inspect outputs/spacer/model.step examples/spacer/manifest.jsonl
gopr score examples/spacer/manifest.jsonl --steps outputs
```

The spacer has a 30 mm outer diameter, a 12 mm through bore and a 12 mm length. The example should produce one valid STEP, three passed facts and 100% Structural Yield. The output directory contains the operation graph, STEP file and build report.

## Operation catalog

<table>
  <tr>
    <td width="33%" align="center"><a href="examples/operations/gear.json"><img src="assets/readme/gear.png" width="192" alt="24-tooth external spur gear"><br><strong>Gear</strong></a></td>
    <td width="33%" align="center"><a href="examples/operations/profile.json"><img src="assets/readme/profile.png" width="192" alt="Link joining two circular bosses"><br><strong>Profile</strong></a></td>
    <td width="33%" align="center"><a href="examples/operations/spring.json"><img src="assets/readme/spring.png" width="192" alt="Helical coil spring"><br><strong>Spring</strong></a></td>
  </tr>
</table>

Each of the **20 operators** has a typed specification, an agent card, a geometry kernel and a runnable example.

| Function | Operations |
| --- | --- |
| Bodies and added features | `block`, `cylinder`, `cone`, `sphere`, `prism`, `rib`, `rod`, `gear`, `profile`, `spring` |
| Material removal | `hole`, `pocket`, `slot`, `groove`, `flat`, `step`, `spline`, `thread` |
| Edge finishing | `fillet`, `chamfer` |

The [operation examples](examples/operations/) contain one complete graph per operator, including any supporting features. To build the website's 24-tooth external spur gear, run:

```sh
gopr build examples/operations/gear.json --output outputs/gear
```

The [profile example](examples/operations/profile.json) joins two circular bosses into a link. The [spring example](examples/operations/spring.json) sets the wire and mean coil diameters, free length, active turns and end treatment.

## Generate from text

The supplied model adapter serves Qwen3.5-9B over a local vLLM Unix socket on CUDA GPUs (our benchmark experiments were conducted on a 6× NVIDIA H100 server; a single GPU suffices to serve Qwen3.5-9B). Install the agent dependencies and start vLLM; the example uses the same model ID for serving and tokenization:

```sh
python -m pip install '.[agent]'
mkdir -p outputs
vllm serve Qwen/Qwen3.5-9B --uds "$PWD/outputs/model.sock" \
  --max-model-len 16384 --dtype bfloat16 --generation-config vllm
```

In a second shell with the same environment active, run one requirement with `gopr generate` or an entire JSONL split with `gopr run-benchmark`:

```sh
gopr generate examples/spacer/prompt.txt --socket "$PWD/outputs/model.sock" --output outputs/agent
gopr run-benchmark benchmark/dev.jsonl --socket "$PWD/outputs/model.sock" \
  --output outputs/dev_run --manifest benchmark/manifests/dev.jsonl --resume
```

Replace the text file to model your own part. For local weights, supply the served name with `--model` and its tokenizer directory with `--tokenizer`. Each stage records the request, response, accepted edits and repair feedback in `trace.jsonl`. Inspect `result.json` for terminal status and, on success, `build_report.step_path` for the selected STEP. A successful export establishes geometric validity; feature compliance is evaluated separately. The structural build represents threads by their verified host surfaces and annotations. Use `gopr build --geometry exact` to request modeled thread geometry for a supplied graph.

## Evaluate a collection

The released [MHCAD benchmark](benchmark/) expands the paper's 300 *Machinery's Handbook* prompts with 30 newly added parts, comprising 330 primary prompts (60 development and 270 test) plus 54 alternate wordings, paired with 1,743 scored facts assessed by value-level B-rep checks. The project page [illustrates the eight families of geometry checks and compares the released check set with the paper's 300-prompt evaluation](https://pangyt233.github.io/GOPR-CAD/#checks).

Supply a JSON Lines manifest with one row per case. Each row declares an `id`, a STEP path relative to `--steps`, a list of `scored_facts` and the associated `checks`. A check names its predicate, arguments, role and linked fact IDs. Include a solid check with ID `c0` in each case. The [spacer manifest](examples/spacer/manifest.jsonl) illustrates how a single cylinder measurement can support separate diameter and length requirements. The [benchmark manifests](benchmark/manifests/) provide the scoring data for both splits and the alternative wordings. To score a submission, place its generated STEP files in the layout described in the [benchmark guide](benchmark/README.md).

`gopr inspect` returns the measurements for one STEP (pass `--id <prompt_id>` when inspecting against a multi-case manifest). `gopr score` aggregates checks with the `fact` role over the declared scored facts. A fact passes when all its measured checks pass. A failed check fails the fact. Missing measurements and checker exceptions can leave a fact undetermined and earn zero credit. Exact helical tooth geometry is unmeasured under the structural profile. Thread-core checks measure the surviving cylindrical support.

| Metric | Calculation |
| --- | --- |
| STEP rate | Cases with a submitted STEP file divided by all cases |
| Structural Fidelity | Passed scored facts divided by scored facts on valid reimported B-reps |
| Structural Yield | Passed scored facts divided by all scored facts, including missing or invalid submissions |
| All facts passed | Cases with one valid solid, a passing solid check and every scored fact satisfied |

The eight check families are **size**, **holes and patterns**, **threads**, **grooves and keyseats**, **edges**, **position**, **profiles** and **solid**. Each linked fact counts once per applicable family. Empty denominators are reported as JSON `null`.

The [mechanical training and evaluation collection](benchmark/mechanical/) additionally provides 500 SFT candidates, 250 RL candidates, 60 selection designs and 100 test designs, with fixed scoring manifests. The two training pools share 100 designs.

## Verify the installation

For a step-by-step walkthrough with expected outputs, see the [testing guide](TESTING.md).

```sh
python -m pip install '.[test]'
python -m pytest -q
```

The test suite builds and reimports the 20 catalog examples, exercises the agent's parameter binding for gears, profiles and springs, and checks scoring on valid, missing and corrupt submissions. A recorded [flange-coupling trajectory](examples/flange_coupling/actions.json) exercises stage transitions and repair, then compares the compiled graph digest with the original.

## Repository layout

| Path | Contents |
| --- | --- |
| `src/gopr/agent/` | Progressive reasoning stages (`DESIGN`, `RECALL_COARSE`, `RECALL_FINE`, `RELATION`, `PARAM`, `BUILD`, implementing *Design → Recall → Relation → Parameter → Execute*), tool interface, cards, repair, model adapter and build worker |
| `src/gopr/oplib/` | Typed operations, relations and CadQuery/OpenCascade kernels |
| `src/gopr/benchmark/` | Geometry predicates, structural inspection and fact-level scoring |
| `examples/` | Catalog graphs, a worked scoring manifest and recorded agent actions |
| `tests/` | End-to-end compilation, replay and scoring tests |

## Citation

```bibtex
@article{pang2026gopr,
  title={GOPR-CAD: Graph-of-Operations Progressive Reasoning for CAD Generation},
  author={Pang, Yitian and Li, Yifan and Yue, Xiaowei and Zheng, Li},
  journal={arXiv preprint arXiv:2611.11470},
  year={2026}
}
```

## License

The source code in this repository is released under the [MIT License](LICENSE). The MHCAD benchmark prompts and scoring manifests in [`benchmark/`](benchmark/) are released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
