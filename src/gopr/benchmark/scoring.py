"""Structural Fidelity and Structural Yield over declared, scored facts."""

import json
from pathlib import Path

from .checks import inspect_step

GROUPS = {
    "Size": ("extent", "od", "obb", "axial", "radius_at", "cyl"),
    "Holes & patterns": ("radial_hole", "floor", "holes", "hole_spacing"),
    "Threads": ("thread", "thread_core"),
    "Grooves & keyseats": ("groove", "keyseat", "ring_depth"),
    "Edges": ("chamfer",),
    "Position": ("pair", "axis_plane", "incline"),
    "Profiles": (
        "ring",
        "torus",
        "cone",
        "radial_planes",
        "sphere",
        "root",
        "spring",
        "polygon",
        "cam",
    ),
    "Solid": ("solid",),
}
GROUP_FOR = {pred: group for group, preds in GROUPS.items() for pred in preds}


def _unique_ids(ids, name):
    if (
        not isinstance(ids, list)
        or any(not isinstance(x, str) or not x for x in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError(f"{name} must be an array of unique nonempty string IDs")
    return ids


def _score_case(row, path):
    selected = _unique_ids(row["scored_facts"], "scored_facts")
    checks = [c for c in row["checks"] if c["role"] == "fact"]
    _unique_ids([c["id"] for c in checks], "check IDs")
    if not any(c["id"] == "c0" and c["pred"] == "solid" for c in checks):
        raise ValueError("The case must include the c0 solid validity check")
    for c in checks:
        _unique_ids(c["facts"], "check.facts")
    case = inspect_step(path, checks)
    facts = []
    for fid in selected:
        related = [r for c, r in zip(checks, case["checks"]) if fid in c["facts"]]
        measured = [r["ok"] for r in related if r.get("status") != "NOT_EVALUATED"]
        ok = (
            False if False in measured else True if measured and all(measured) else None
        )
        groups = sorted(
            {GROUP_FOR[r["pred"]] for r in related if r["pred"] in GROUP_FOR}
        )
        facts.append({"id": fid, "ok": ok, "groups": groups})
    solid = next(r for r in case["checks"] if r["id"] == "c0")
    return {
        **case,
        "id": row["id"],
        "facts": facts,
        "all_facts_pass": case["valid"]
        and solid["ok"] is True
        and all(f["ok"] is True for f in facts),
    }


def score(manifest: Path, step_root: Path) -> dict:
    cases = []
    seen = set()
    root = step_root.resolve()
    if not root.is_dir():
        raise ValueError(f"STEP root is not a directory: {root}")
    for line in manifest.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        case_id = row["id"]
        if not isinstance(case_id, str) or not case_id or case_id in seen:
            raise ValueError(f"Missing or duplicate case ID: {case_id!r}")
        seen.add(case_id)
        path = (root / row["step"]).resolve()
        if Path(row["step"]).is_absolute() or not path.is_relative_to(root):
            raise ValueError("STEP paths must be relative to the supplied STEP root")
        cases.append(_score_case(row, path))
    if not cases:
        raise ValueError("No cases in manifest")
    facts = [f for c in cases for f in c["facts"]]
    passed = sum(f["ok"] is True for f in facts)
    total = len(facts)
    valid_total = sum(len(c["facts"]) for c in cases if c["valid"])
    groups = {}
    for group in GROUPS:
        members = [f for f in facts if group in f["groups"]]
        count = sum(f["ok"] is True for f in members)
        groups[group] = {
            "passed": count,
            "total": len(members),
            "yield_percent": 100 * count / len(members) if members else None,
        }
    return {
        "cases": len(cases),
        "step_files": sum(c["step_found"] for c in cases),
        "step_percent": 100 * sum(c["step_found"] for c in cases) / len(cases),
        "valid_breps": sum(c["valid"] for c in cases),
        "all_facts_pass": sum(c["all_facts_pass"] for c in cases),
        "facts_passed": passed,
        "facts_total": total,
        "facts_on_valid_breps": valid_total,
        "structural_fidelity_percent": 100 * passed / valid_total
        if valid_total
        else None,
        "structural_yield_percent": 100 * passed / total if total else None,
        "groups": groups,
        "per_case": cases,
    }
