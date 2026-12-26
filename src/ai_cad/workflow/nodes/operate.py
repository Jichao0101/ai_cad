from ai_cad.contracts import Execute, RequestRejected, State


def operate(state: State, call: Execute) -> State:
    action = state["action"]
    try:
        reply = call(action["tool"], {**action["args"], "input_version": state["input_version"]}, state=state)
    except RequestRejected as exc:
        return {"outcome": "rejected", "reason": str(exc)}
    return {"observations": [*state["observations"], {"tool": action["tool"], "args": action["args"], "result": reply}]}
