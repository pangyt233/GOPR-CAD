"""Offline STEP checks using the structural geometry profile."""

from pathlib import Path

import cadquery as cq

from . import dimensional
from ..agent.structural import cylindrical_bands


def _axis(part, selector):
    if "helix" in selector:
        raise ValueError("A helix axis requires exact tooth geometry")
    if "any" in selector:
        for choice in selector["any"]:
            try:
                return _axis(part, choice)
            except (ValueError, dimensional.CheckError):
                continue
        raise ValueError("No structural axis selector resolves")
    return dimensional.axis_of(part, selector)


def _thread_support(part, args):
    axis = _axis(part, args["axis"])
    d, pitch, kind = args["d"], args["p"], args["kind"]
    band = (
        (d - 0.3, d + 0.05)
        if kind == "ext"
        else (d - 1.082532 * pitch - 0.03, d - pitch + 0.15)
    )
    strips = []
    for face in part.faces:
        if (
            face["type"] != "cyl"
            or face["kind"] != kind
            or not band[0] <= 2 * face["r"] <= band[1]
        ):
            continue
        if not axis.coaxial(face["loc"], face["dir"]):
            continue
        base = axis.t(face["loc"])
        sign = float(dimensional.np.dot(axis.d, face["dir"]))
        for lo, hi in cylindrical_bands(face["face"]):
            strips.append(sorted((base + sign * lo, base + sign * hi)))
    intervals = []
    for lo, hi in sorted(strips):
        if intervals and lo <= intervals[-1][1] + 0.001:
            intervals[-1][1] = max(intervals[-1][1], hi)
        else:
            intervals.append([lo, hi])
    lengths = args.get("lengths") or (
        [args["length"]] if args.get("length") is not None else []
    )
    required = max(
        [2 * pitch, 2.0] + [x[0] if isinstance(x, list) else x for x in lengths]
    )
    end = (
        dimensional.end_of(part, axis, args["at_end"])
        if args.get("at_end") is not None
        else None
    )
    ok = any(
        hi - lo + 0.5 >= required
        and (end is None or min(abs(lo - end), abs(hi - end)) <= 1.5 * pitch + 0.5)
        for lo, hi in intervals
    )
    return ok, intervals


def inspect_step(path: Path, checks: list) -> dict:
    """Evaluate each supplied predicate on a single valid reimported solid."""
    if any(check["pred"] == "mechanical" for check in checks):
        from .mechanical.inspection import inspect_mechanical

        return inspect_mechanical(Path(path), checks)
    found = path.is_file()
    part = None
    error = "Missing STEP"
    if found:
        try:
            roots = cq.importers.importStep(str(path)).vals()
            if sum(len(shape.Solids()) for shape in roots) == 1 and all(
                shape.isValid() for shape in roots
            ):
                part = dimensional.Part(
                    next(shape for shape in roots if shape.Solids())
                )
                error = None
            else:
                error = "Expected a single valid solid"
        except Exception as exc:
            error = f"STEP import or geometry analysis failed: {exc}"

    results = []
    for check in checks:
        pred = check["pred"]
        if pred not in dimensional.PREDICATES:
            raise ValueError(f"Unknown predicate: {pred}")
        row = {"id": check["id"], "pred": pred}
        if part is None:
            row.update(ok=False, detail=error)
        else:
            try:
                if pred == "thread":
                    row.update(
                        ok=None,
                        status="NOT_EVALUATED",
                        detail="Exact thread geometry is unmeasured",
                    )
                elif pred == "thread_core":
                    ok, intervals = _thread_support(part, check["args"])
                    row.update(
                        ok=ok,
                        intervals=intervals,
                        detail="Surviving cylindrical support",
                    )
                else:
                    row.update(dimensional.run_check(part, check))
            except Exception as exc:
                row.update(ok=None, detail=f"{type(exc).__name__}: {exc}")
        results.append(row)
    return {
        "step_found": found,
        "valid": part is not None,
        "analysis_error": error,
        "checks": results,
    }
