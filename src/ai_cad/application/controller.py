from uuid import uuid4

from ai_cad.contracts import Task
from ai_cad.core.executor import Binding, Executor
from ai_cad.runtime.graph import compile_graph


class Controller:
    def __init__(self, bindings: tuple[Binding, ...], allowed: frozenset[str]):
        self._bindings = bindings
        self._allowed = allowed

    def run(self, task: Task) -> dict:
        if not task.goal.strip() or not task.input_version.strip():
            raise ValueError("Missing goal or input version")
        if type(task.budget) is not int or task.budget <= 0:
            raise ValueError("Expected a positive action budget")
        if not task.permitted <= self._allowed:
            raise PermissionError("Scope exceeds application policy")
        graph = compile_graph(Executor(self._bindings, task))
        return graph.invoke({
            "run_id": uuid4().hex, "goal": task.goal, "input_version": task.input_version,
            "remaining": task.budget, "observations": [],
        }, config={"recursion_limit": 2 * task.budget + 4})
