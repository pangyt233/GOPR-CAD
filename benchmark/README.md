# MHCAD benchmark

The main evaluation contains 330 natural-language requests for mechanical parts. Each JSON Lines record contains a unique `prompt_id` and the original `prompt`. Dimensions and standards are part of the request text.

| File | Records | Use |
| --- | ---: | --- |
| [dev.jsonl](dev.jsonl) | 60 | Development |
| [test.jsonl](test.jsonl) | 270 | Test evaluation |
| [rewrites.jsonl](rewrites.jsonl) | 54 | Alternative wordings of test requests. Remove the `.r` suffix to find the corresponding test ID. |

The 54 rewrites are additional phrasings of existing parts. The main evaluation counts each of the 330 primary requests once.

To try one development prompt with the command-line agent, run this from the repository root, then use the resulting text file with `gopr generate`:

```sh
mkdir -p outputs
python -c 'import json; print(json.loads(open("benchmark/dev.jsonl", encoding="utf-8").readline())["prompt"])' > outputs/prompt.txt
```

## Score generated parts

Each scoring manifest uses the same IDs as its prompt file. Store each submission at `outputs/steps/<prompt_id>/model.step`. Run the commands below from the repository root with the package installed.

| Manifest | Cases | Scored facts |
| --- | ---: | ---: |
| [Development](manifests/dev.jsonl) | 60 | 315 |
| [Test](manifests/test.jsonl) | 270 | 1,428 |
| [Alternative wordings](manifests/rewrites.jsonl) | 54 | 283 |

```sh
mkdir -p outputs/steps
gopr score benchmark/manifests/dev.jsonl --steps outputs/steps > outputs/dev-scores.json
gopr score benchmark/manifests/test.jsonl --steps outputs/steps > outputs/test-scores.json
```

`scored_facts` lists the fact IDs in the denominator. Each geometric check supplies a predicate, its arguments, its role and the fact IDs it measures. The scorer combines checks with the `fact` role and reports per-case outcomes and aggregate scores. Missing submissions remain in the yield denominator. For a rewrite evaluation, use the rewrite prompt IDs as output directory names and score against the alternative-wordings manifest. Each rewrite inherits the original part's checks.

Use the prompt text as the input to generation. Apply the scoring manifest to the exported STEP files afterward.
