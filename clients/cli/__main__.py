"""Offline assembly check only. No model, network, credentials or CAD required."""
from tempfile import TemporaryDirectory

from ai_cad.bootstrap import assemble
from ai_cad.core.executor import Binding
from ai_cad.contracts import Task, Tool


def request(payload):
    if payload["observations"]:
        return {"finish": "offline check only"}
    return {"tool": "fixture.read", "args": {}}


def start(controller, task):
    run = controller.create(task)
    print(f"Task {run}", flush=True)
    return controller.advance(run)


def check(root):
    controller = assemble(
        Binding(Tool("model.decide", "model", "Static test planner"), request),
        Binding(Tool("fixture.read", "knowledge", "Static test record"),
                lambda p: {"status": "observed", "value": "fixture"}),
        root=root,
    )
    result = start(controller, Task("check graph", "offline", frozenset({"model.decide", "fixture.read"}), 2))
    if result.get("outcome") != "review" or len(result["observations"]) != 1:
        raise RuntimeError(result)
    print("Offline graph OK. No CAD or model connected.")


if __name__ == "__main__":
    with TemporaryDirectory() as work:
        check(work)
