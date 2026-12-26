from ai_cad.contracts import Execute, State


def decide(state: State, call: Execute) -> State:
    if state["remaining"] <= 0:
        return {"outcome": "stopped", "reason": "budget"}
    result = call("model.decide", {
        "goal": state["goal"], "input_version": state["input_version"],
        "observations": state["observations"],
    })
    if set(result) == {"finish"} and isinstance(result["finish"], str):
        latest = next((o["result"]["status"] for o in reversed(state["observations"])
                       if o["result"].get("status") in ("trial_ready", "check_failed")), None)
        if latest == "check_failed":
            return {"outcome": "stopped", "reason": "check_failed"}
        return {"outcome": "review", "reason": result["finish"]}
    if (set(result) != {"tool", "args"} or not isinstance(result["args"], dict)
            or not isinstance(result["tool"], str) or result["tool"].startswith("model.")
            or "input_version" in result["args"]):
        return {"outcome": "rejected", "reason": "invalid_proposal"}
    return {"action": result, "remaining": state["remaining"] - 1, "outcome": "requested"}
