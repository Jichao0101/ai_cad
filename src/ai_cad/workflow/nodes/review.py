from ai_cad.contracts import State
from ai_cad.core.journal import fingerprint


def report_id(state):
    return fingerprint({k: state[k] for k in ("run_id", "input_version", "reason", "observations")})


def review(state: State, wait) -> State:
    # This node can restart after an interrupt. Never issue a CAD request here.
    report = report_id(state)
    response = wait({"report_id": report, "input_version": state["input_version"]})
    if response["report_id"] != report:
        raise ValueError("Stale report")
    return {"outcome": "accepted" if response["accept"] else "rejected",
            "report_id": report, "approval": response}
