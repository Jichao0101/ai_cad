from ai_cad.contracts import State
from ai_cad.workflow.dynamic.execute import advance


def evaluate(state: State) -> State:
    if state["outcome"] == "rejected":
        return {"outcome": "rejected", "reason": state["reason"]}
    result = state["observations"][-1]["result"]
    if result.get("status") not in ("observed", "unavailable", "check_failed", "trial_ready"):
        return {"outcome": "stopped", "reason": "unverified_effect"}
    return advance(state, result)
