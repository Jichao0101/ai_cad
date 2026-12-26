from ai_cad.contracts import Execute, State
from ai_cad.contracts.plan import parse_action


def decide(state: State, call: Execute) -> State:
    if state["remaining"] <= 0:
        return {"outcome": "stopped", "reason": "budget"}
    result = call("model.decide", {
        "goal": state["goal"], "input_version": state["input_version"],
        "observations": state["observations"], "remaining": state["remaining"],
    })
    if set(result) == {"finish"} and isinstance(result["finish"], str) and result["finish"].strip():
        latest = next((o["result"]["status"] for o in reversed(state["observations"])
                       if o["result"].get("status") in ("trial_ready", "check_failed")), None)
        if latest == "check_failed":
            return {"outcome": "stopped", "reason": "check_failed"}
        return {"outcome": "review", "reason": result["finish"]}
    try:
        action = parse_action(result)
    except ValueError:
        return {"outcome": "rejected", "reason": "invalid_proposal"}
    return {"action": action, "remaining": state["remaining"] - 1, "outcome": "requested"}
