from ai_cad.contracts import Execute, RequestRejected, State


def operate(state: State, call: Execute) -> State:
    action = state["action"]
    try:
        reply = call(action["tool"], {**action["args"], "input_version": state["input_version"]}, state=state)
    except RequestRejected as exc:
        return {"outcome": "rejected", "reason": str(exc)}
    record = {**action, "result": reply}
    if state.get("step"):
        record.update(step=state["step"], workflow=state["workflow"],
                      plan_start=len(state["observations"]) - len(state["results"]))
    return {"observations": [*state["observations"], record]}
