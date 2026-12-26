from ai_cad.contracts import State
from ai_cad.workflow.dynamic.execute import advance


def evaluate(state: State) -> State:
    if state["outcome"] == "rejected":
        return {"outcome": "rejected", "reason": state["reason"]}
    result = state["observations"][-1]["result"]
    if result.get("status") not in ("observed", "unavailable", "check_failed", "trial_ready"):
        return {"outcome": "stopped", "reason": "unverified_effect"}
    if result["status"] in ("unavailable", "check_failed") or result.get("planning_issue"):
        step = state.get("step") or {}
        feedback = {
            "at": step.get("id", state["action"]["tool"]),
            "status": result["status"],
            "issue": result.get("planning_issue") or result.get("reason", result["status"]),
            "skipped": [{k: item[k] for k in ("id", "tool", "args", "expect")}
                        for item in state.get("queue", [])],
        }
        *history, record = state["observations"]
        # Keep the failed operation and unexecuted tail in the same review record.
        return {"outcome": "observed", "step": {}, "queue": [], "results": {},
                "observations": [*history, dict(record, feedback=feedback)]}
    return advance(state, result)
