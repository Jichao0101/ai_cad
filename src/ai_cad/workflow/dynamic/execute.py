"""Materialize an admitted action from the current plan's observed outputs only."""
from ai_cad.contracts import RequestRejected

from .validate import compatible


def materialize(step, results):
    args = {}
    for key, value in step["args"].items():
        if key in step.get("parameters", {}):
            value = step["parameters"][key]["value"]
        elif isinstance(value, dict):
            origin = results.get(value["from"], {})
            value = origin.get(value["field"])
        if not compatible(step["inputs"][key], value):
            raise RequestRejected(f"{step['id']}:invalid_runtime_reference")
        if step["inputs"][key] == "role" and value not in step["roles"]:
            raise RequestRejected(f"{step['id']}:unbound_role")
        args[key] = value
    return {"tool": step["tool"], "args": args}


def begin(steps, workflow):
    first, *queue = steps
    return {"action": materialize(first, {}), "step": first, "queue": queue,
            "workflow": workflow, "results": {}}


def advance(state, result):
    step = state.get("step")
    if not step:
        return {"outcome": "observed", "queue": [], "step": {}, "results": {}}
    expected = "trial_ready" if step.get("writes") else "observed"
    if result["status"] != expected:
        return {"outcome": "stopped", "reason": f"{step['id']}:invalid_status"}
    field = step["expect"]
    if not compatible(step["outputs"][field], result.get(field)):
        return {"outcome": "stopped", "reason": f"{step['id']}:invalid_result"}
    if not state["queue"]:
        return {"outcome": "observed", "step": {}, "results": {}}
    if state["remaining"] <= 0:
        return {"outcome": "stopped", "reason": "budget"}
    results = {**state["results"], step["id"]: result}
    following, *queue = state["queue"]
    try:
        action = materialize(following, results)
    except RequestRejected as exc:
        return {"outcome": "stopped", "reason": str(exc)}
    return {"outcome": "next_operation", "step": following, "queue": queue,
            "results": results, "action": action, "remaining": state["remaining"] - 1}
