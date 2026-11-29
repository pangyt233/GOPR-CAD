"""Validate the public mechanical splits and exercise their geometry scorer."""

import hashlib
import json
from pathlib import Path

import cadquery as cq
import pytest

from gopr.benchmark.checks import inspect_step
from gopr.benchmark.mechanical.fact_ids import FACT_IDS
from gopr.benchmark.mechanical.inspection import _register_evaluation_cases
from gopr.benchmark.scoring import score

DATA = Path(__file__).resolve().parents[1] / "benchmark" / "mechanical"


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_release_integrity():
    hashes = json.loads((DATA / "checksums.json").read_text())["files"]
    for name, digest in hashes.items():
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == digest, name
    ids = {}
    for split, count, facts in [
        ("sft", 500, 1510),
        ("rl", 250, 887),
        ("dev", 60, 224),
        ("test", 100, 378),
    ]:
        prompts = rows(DATA / f"{split}.jsonl")
        manifest = rows(DATA / "manifests" / f"{split}.jsonl")
        ids[split] = {r["prompt_id"] for r in prompts}
        assert len(prompts) == len(ids[split]) == count
        assert ids[split] == {r["id"] for r in manifest}
        assert sum(len(r["scored_facts"]) for r in manifest) == facts
        for r in manifest:
            assert r["scored_facts"] == FACT_IDS[r["id"]]
            assert {f for c in r["checks"] for f in c["facts"]} == set(
                r["scored_facts"]
            )
    assert len(ids["sft"] & ids["rl"]) == 100
    assert len(ids["sft"] | ids["rl"]) == 650
    assert not (ids["dev"] & ids["test"])
    assert not ((ids["dev"] | ids["test"]) & (ids["sft"] | ids["rl"]))
    assert set.union(*ids.values()) == set(FACT_IDS)
    admitted = json.loads((DATA / "sft_admission.json").read_text())
    assert len(set(admitted["prompt_ids"])) == 430
    assert set(admitted["prompt_ids"]) <= ids["sft"]
    assert admitted["stage_samples"] == 2150
    _register_evaluation_cases()
    _register_evaluation_cases()


def test_missing_test_split(tmp_path):
    result = score(DATA / "manifests" / "test.jsonl", tmp_path)
    assert result["cases"] == 100
    assert result["facts_total"] == 378
    assert result["valid_breps"] == result["facts_passed"] == 0
    assert result["structural_yield_percent"] == 0


def test_pin_geometry_and_invalid_file(tmp_path):
    row = next(r for r in rows(DATA / "manifests" / "sft.jsonl") if r["id"] == "S01")
    path = tmp_path / "pin.step"
    good = cq.Workplane("XY").circle(8).extrude(48).edges("%Circle").chamfer(0.8)
    cq.exporters.export(good, str(path))
    result = inspect_step(path, row["checks"])
    assert result["valid"] and all(c["ok"] for c in result["checks"])
    cq.exporters.export(cq.Workplane("XY").circle(8).extrude(48), str(path))
    result = inspect_step(path, row["checks"])
    assert result["valid"] and any(c["ok"] is False for c in result["checks"])
    path.write_text("not a STEP")
    result = inspect_step(path, row["checks"])
    assert not result["valid"] and not any(c["ok"] for c in result["checks"])
    mixed = row["checks"] + rows(DATA / "manifests" / "test.jsonl")[0]["checks"][1:]
    with pytest.raises(ValueError, match="one released case"):
        inspect_step(path, mixed)
