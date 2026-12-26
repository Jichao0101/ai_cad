from ai_cad.contracts import State
from ai_cad.workflow.dynamic.execute import advance
from ai_cad.workflow.nodes.compare import assess, compare


def evaluate(state: State, *, study=None) -> State:
    if state["outcome"] in ("rejected", "stopped"):
        return {"outcome": state["outcome"], "reason": state["reason"]}
    result = state["observations"][-1]["result"]
    if result.get("status") not in ("observed", "unavailable", "check_failed", "trial_ready"):
        return {"outcome": "stopped", "reason": "unverified_effect"}
    issue = None
    if study and result["status"] in ("trial_ready", "check_failed"):
        evaluation = assess(state["observations"][-1], study, state["input_version"])
        if evaluation != "feasible":
            issue = evaluation
    if issue or result["status"] in ("unavailable", "check_failed") or result.get("planning_issue"):
        step = state.get("step") or {}
        feedback = {
            "at": step.get("id", state["action"]["tool"]),
            "status": result["status"],
            "issue": result.get("planning_issue") or result.get("reason") or issue or result["status"],
            "skipped": [{k: item[k] for k in ("id", "tool", "args", "expect")}
                        for item in state.get("queue", [])],
        }
        *history, record = state["observations"]
        entry = dict(record, feedback=feedback)
        response = {"outcome": "observed", "step": {}, "queue": [], "results": {},
                    "observations": [*history, entry]}
        if issue == "incomplete_evidence":
            return {**response, **compare(state, study=study)}
        if issue or result["status"] == "check_failed":
            # One task currently owns one repair target. Changing method or file does not reset it.
            retries = sum("failed_attempt" in o for o in history)
            entry["failed_attempt"] = {"number": retries + 1, "retries": retries, "retry_limit": 3}
            if retries >= 3:
                if study:
                    detail = compare(state, study=study)["comparison"]
                    response["comparison"] = dict(detail, selected=None)
                return dict(response, outcome="stopped", reason="retry_limit")
        return response
    return advance(state, result)
