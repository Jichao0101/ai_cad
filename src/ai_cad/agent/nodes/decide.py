from ai_cad.contracts import Execute, RequestRejected, State
from ai_cad.contracts.tool import BudgetExhausted


def decide(state: State, call: Execute) -> State:
    if state["remaining"] <= 0:
        return {"outcome": "stopped", "reason": "budget"}
    try:
        result = call("model.decide", {
            "goal": state["goal"], "input_version": state["input_version"],
            "observations": state["observations"], "remaining": state["remaining"],
            **({"revision": {"opinion": state["revisions"][-1]["opinion"],
                             "start": state["revision_start"]}} if state.get("revisions") else {}),
        })
    except BudgetExhausted as exc:
        return {"outcome": "stopped", "reason": str(exc)}
    if set(result) == {"clarify"} and isinstance(result["clarify"], str) and result["clarify"].strip():
        if any(o["result"].get("status") in ("trial_ready", "check_failed") for o in state["observations"]):
            return {"outcome": "stopped", "reason": "trial_requires_review"}
        return {"outcome": "stopped", "reason": "clarification_required", "question": result["clarify"]}
    if set(result) == {"finish"} and isinstance(result["finish"], str) and result["finish"].strip():
        current = state["observations"][state.get("revision_start", 0):]
        latest = next((o["result"]["status"] for o in reversed(current)
                       if o["result"].get("status") in ("trial_ready", "check_failed")), None)
        if state.get("revisions") and latest is None:
            return {"outcome": "stopped", "reason": "revision_missing_candidate"}
        if latest == "check_failed":
            return {"outcome": "stopped", "reason": "check_failed"}
        return {"outcome": "review", "reason": result["finish"]}
    try:
        prepared = call.prepare(result, state)
    except RequestRejected as exc:
        return {"outcome": "rejected", "reason": str(exc)}
    except ValueError:
        return {"outcome": "rejected", "reason": "invalid_proposal"}
    return {**prepared, "remaining": state["remaining"] - 1, "outcome": "requested"}
