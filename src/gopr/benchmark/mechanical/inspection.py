"""Read STEP solids against the released mechanical requirement predicates."""

from threading import Lock

import cadquery as cq

from .. import dimensional
from . import axial_admission, prototype_checker
from .evaluation_cases import CASES
from .fact_ids import FACT_IDS

_registration_lock = Lock()
_registered = False


def _register_evaluation_cases():
    global _registered
    with _registration_lock:
        if _registered:
            return
        for case, recipe in CASES.items():
            module = getattr(axial_admission, recipe["module"])
            if case not in axial_admission.CASE_FACTS:
                module.add_case(case, *recipe["arguments"])
                axial_admission.OTHER_CASES[case] = module
                axial_admission.CASE_FACTS[case] = module.FACTS[case]
            if list(axial_admission.CASE_FACTS[case]) != FACT_IDS[case]:
                raise ValueError(f"Fact registration mismatch for {case}")
        _registered = True


def inspect_mechanical(step, checks):
    _register_evaluation_cases()
    declared = [c for c in checks if c["pred"] == "mechanical"]
    cases = {c["args"]["case"] for c in declared}
    if len(cases) != 1:
        raise ValueError("Mechanical checks must belong to one released case")
    case = cases.pop()
    if case not in FACT_IDS:
        raise ValueError(f"Unknown mechanical case: {case}")
    if any(c["args"]["fact"] not in FACT_IDS[case] for c in declared):
        raise ValueError(f"Unknown scored fact for {case}")
    if any(c["pred"] not in ("solid", "mechanical") for c in checks):
        raise ValueError("Mechanical cases support solid and mechanical predicates")

    found = step.is_file()
    valid = False
    error = None
    part = None
    if found:
        try:
            roots = cq.importers.importStep(str(step)).vals()
            valid = (
                len(roots) == 1 and len(roots[0].Solids()) == 1 and roots[0].isValid()
            )
            if valid:
                part = dimensional.Part(roots[0])
            else:
                error = "Expected one valid solid on STEP readback"
        except Exception as exc:
            error = f"STEP import or geometry analysis failed: {exc}"
    else:
        error = "STEP file is missing"

    outcomes = dict.fromkeys(FACT_IDS[case], False)
    if part is not None:
        try:
            if case in axial_admission.CASE_FACTS:
                module = axial_admission.OTHER_CASES.get(case, axial_admission)
                predicates = module.checks(case, part)
            else:
                predicates = prototype_checker.truth_checks(case, part)
            if len(predicates) != len(FACT_IDS[case]):
                raise ValueError("Predicates and scored facts disagree")
        except dimensional.CheckError:
            predicates = None
        except Exception as exc:
            predicates = None
            outcomes = dict.fromkeys(FACT_IDS[case], None)
            error = f"Geometry checks failed: {type(exc).__name__}: {exc}"
        if predicates is not None:
            for fact, predicate in zip(FACT_IDS[case], predicates):
                try:
                    outcomes[fact] = bool(predicate())
                except dimensional.CheckError:
                    outcomes[fact] = False
                except Exception as exc:
                    if case in axial_admission.CASE_FACTS:
                        # The formal family scorer treats a failed evaluation
                        # as an undetermined case.
                        outcomes = dict.fromkeys(FACT_IDS[case], None)
                        error = f"Geometry checks failed: {type(exc).__name__}: {exc}"
                        break
                    outcomes[fact] = None

    rows = []
    for check in checks:
        ok = valid if check["pred"] == "solid" else outcomes[check["args"]["fact"]]
        rows.append({"id": check["id"], "pred": check["pred"], "ok": ok})
    return {
        "step_found": found,
        "valid": valid,
        "analysis_error": error,
        "checks": rows,
    }
