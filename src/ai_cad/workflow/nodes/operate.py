from ai_cad.contracts import Execute, RequestRejected, State
from ai_cad.contracts.tool import BudgetExhausted


def operate(state: State, call: Execute) -> State:
    action = state["action"]
    try:
        reply = call(action["tool"], {**action["args"], "input_version": state["input_version"]}, state=state)
    except BudgetExhausted as exc:
        return {"outcome": "stopped", "reason": str(exc), "queue": [], "step": {}, "results": {},
                "refusal": {"tool": action["tool"], "at": state.get("step", {}).get("id", action["tool"]),
                            "skipped": [s["id"] for s in state.get("queue", [])]}}
    except RequestRejected as exc:
        active = state.get("step") or {}
        return {"outcome": "rejected", "reason": str(exc),
                "refusal": {"at": active.get("id", action["tool"]), "tool": action["tool"],
                            "skipped": [s["id"] for s in state.get("queue", [])]},
                "step": {}, "results": {}, "queue": []}
    record = {**action, "result": reply}
    if state.get("step"):
        record.update(step=state["step"], workflow=state["workflow"],
                      plan_start=len(state["observations"]) - len(state["results"]))
    return {"observations": [*state["observations"], record]}
