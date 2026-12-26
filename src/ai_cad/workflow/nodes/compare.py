"""Evaluate independent, same-baseline trials under the rule pinned to the task."""
from dataclasses import asdict
from math import isclose

from ai_cad.contracts import State
from ai_cad.contracts.parameter import number


def assess(record, study, version):
    result = record["result"]
    checks = result.get("readback", {})
    value = checks.get("surface", {}).get("area_mm2")
    if (result.get("input_version") != version or result.get("parent_version") != version
            or not result.get("version") or not result.get("artifact") or not number(value) or value <= 0):
        return "incomplete_evidence"
    if (result["status"] != "trial_ready" or checks.get("passed") is not True
            or not all(checks.get(k) is True for k in (
                "protected_unchanged", "reopened_consistent", "topology_matches"))):
        return "geometry_failed"
    return "feasible" if study.minimum_mm2 <= value <= study.maximum_mm2 else "area_outside_limits"


def compare(state: State, *, study) -> State:
    rows = []
    for record in state["observations"][state.get("revision_start", 0):]:
        result = record["result"]
        if record["tool"] != study.tool or result["status"] not in ("trial_ready", "check_failed"):
            continue
        rows.append({
            "operation_id": result["operation_id"], "artifact": result.get("artifact"),
            "version": result.get("version"), "input": record["args"][study.variable],
            "trial_only": bool(record.get("step", {}).get("trial_only")),
            "area_mm2": result.get("readback", {}).get("surface", {}).get("area_mm2"),
            "assessment": assess(record, study, state["input_version"]),
        })
    detail = {"rule": asdict(study), "candidates": rows, "selected": None}
    eligible = [r for r in rows if r["assessment"] == "feasible"]
    if (not rows or any(r["assessment"] == "incomplete_evidence" for r in rows)
            or len({r["artifact"] for r in rows}) != len(rows)):
        reason = "incomplete_evidence"
    elif not eligible:
        reason = "no_feasible_candidate"
    elif len(eligible) > 1 and not study.preference:
        reason = "preference_required"
    else:
        best = (max if study.preference == "maximize" else min)(r["area_mm2"] for r in eligible)
        winners = [r for r in eligible if isclose(r["area_mm2"], best, rel_tol=1e-9, abs_tol=1e-6)]
        if len(winners) == 1:
            detail["selected"] = winners[0]
            return {"outcome": "review", "reason": "candidate_selected", "comparison": detail}
        reason = "tied_candidates"
    return {"outcome": "stopped", "reason": reason, "comparison": detail}
