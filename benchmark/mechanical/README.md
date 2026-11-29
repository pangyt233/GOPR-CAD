# Mechanical training and evaluation data

This collection contains natural-language mechanical requirements and fixed geometry checks for supervised fine-tuning, reinforcement learning and evaluation. It is separate from the [MHCAD benchmark](../).

| Prompts | Designs | Scored facts | Purpose |
| --- | ---: | ---: | --- |
| [sft.jsonl](sft.jsonl) | 500 | 1,510 | Supervised-training candidates |
| [rl.jsonl](rl.jsonl) | 250 | 887 | Reinforcement-learning candidates |
| [dev.jsonl](dev.jsonl) | 60 | 224 | Checkpoint selection |
| [test.jsonl](test.jsonl) | 100 | 378 | Test evaluation |

Eleven shared designs use different prompt wording in the two training pools; both original wordings are preserved. The training pools share 100 design IDs: 400 are SFT-only, 150 are RL-only, and the union has 650 designs. The selection and test sets share no IDs with training or with each other, giving 810 unique designs overall. These counts describe ID separation; related design families may occur across splits.

[sft_admission.json](sft_admission.json) identifies the 430 candidates admitted to the SFT data, corresponding to 2,150 stage samples. The prompt files preserve the candidate pools; teacher responses and training trajectories are not included in this release.

## Generate and score

Install GOPR-CAD as described in the [root README](../../README.md). From the repository root:

```sh
gopr run-benchmark benchmark/mechanical/test.jsonl \
  --socket "$PWD/outputs/model.sock" --output outputs/mechanical_test \
  --manifest benchmark/mechanical/manifests/test.jsonl --resume
```

For existing predictions, place each STEP at `outputs/mechanical_steps/<prompt_id>/model.step` and run:

```sh
gopr score benchmark/mechanical/manifests/test.jsonl \
  --steps outputs/mechanical_steps > outputs/mechanical_test_scores.json
gopr inspect outputs/mechanical_steps/<prompt_id>/model.step \
  benchmark/mechanical/manifests/test.jsonl --id <prompt_id>
```

Replace `<prompt_id>` with an ID from the prompt file. Use `sft`, `rl` or `dev` instead of `test` for the other splits. `gopr run-benchmark --limit 1` runs a single-case integration check.

## Scoring definition

The [manifests](manifests/) declare the complete scored-fact denominator and its associated checks. The `mechanical` predicate binds each check to a fixed case and fact in [`gopr.benchmark.mechanical`](../../src/gopr/benchmark/mechanical/). The package supplies the case parameters and geometric predicates; no external reference geometry or private data is needed to score a generated STEP. `scoring_cases.json` lists the same fact IDs for convenient inspection.

The scorer reimports the STEP and checks for one valid solid. Geometric requirements include dimensions, openings, patterns, supports, edge treatments and relative placement. Fact predicates and numerical tolerances are preserved from the frozen evaluation. Each fact earns one point when its check passes. Missing or invalid STEP files earn zero facts and remain in the Structural Yield denominator; undetermined checks earn no credit. Overall geometry scores use the same definitions as [MHCAD](../README.md).

Use only the prompt file as model input. Apply the scoring manifests after generation. Each split's published prompt text is its primary wording.

## Integrity and local review

[checksums.json](checksums.json) records SHA-256 digests for the data files and their frozen source receipts. Run the [mechanical release tests](../../tests/test_mechanical.py) to verify file hashes, split membership, admission IDs, scoring registration and missing/corrupt submission handling:

```sh
python -m pytest tests/test_mechanical.py -q
```

The [release validation receipt](release_validation.json) records 31 passing local tests, three installed-wheel tests, and parity on 300 frozen model outputs. An additional bounded reference/negative replay completed 100 checks with no mismatches; it is not an exhaustive replay of all reference assets. Export auditing also confirmed that 134 scoring definitions and 65 shared evaluator definitions retain their original logic. No new model calls were used.

The [testing guide](../../TESTING.md) includes the full installation and geometry checks.

## License

The prompts and scoring manifests are released under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), consistent with the MHCAD data. Cite GOPR-CAD when using this collection.
