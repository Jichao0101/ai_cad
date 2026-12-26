from ai_cad.contracts import Execute, State


def operate(state: State, call: Execute) -> State:
    action = state["action"]
    reply = call(action["tool"], {**action["args"], "input_version": state["input_version"]})
    return {"observations": [*state["observations"], {"tool": action["tool"], "result": reply}]}


def evaluate(state: State) -> State:
    result = state["observations"][-1]["result"]
    if result.get("status") not in ("observed", "unavailable"):
        return {"outcome": "stopped", "reason": "unverified_effect"}
    return {"outcome": "observed"}
