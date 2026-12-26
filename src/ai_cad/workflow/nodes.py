from ai_cad.contracts import Execute, RequestRejected, State


def operate(state: State, call: Execute) -> State:
    action = state["action"]
    try:
        reply = call(action["tool"], {**action["args"], "input_version": state["input_version"]}, state=state)
    except RequestRejected as exc:
        return {"outcome": "rejected", "reason": str(exc)}
    return {"observations": [*state["observations"], {"tool": action["tool"], "result": reply}]}


def evaluate(state: State) -> State:
    if state["outcome"] == "rejected":
        return {"outcome": "rejected", "reason": state["reason"]}
    result = state["observations"][-1]["result"]
    if result.get("status") not in ("observed", "unavailable", "check_failed", "trial_ready"):
        return {"outcome": "stopped", "reason": "unverified_effect"}
    return {"outcome": "observed"}
