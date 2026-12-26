"""Open a durable execution and resume only the recorded wait or unfinished step."""
from contextlib import contextmanager

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from .graph import compile_graph


@contextmanager
def open_graph(directory, run, task, executor, ready=None):
    with SqliteSaver.from_conn_string(str(directory / "graph.sqlite")) as saver:
        yield Driver(compile_graph(executor, saver, task.study, ready), run, task)


class Driver:
    def __init__(self, graph, run, task):
        self.graph = graph
        self.task = task
        self.run = run
        self.config = {"configurable": {"thread_id": run}, "recursion_limit": 2 * task.budget + 8}

    def snapshot(self):
        state = self.graph.get_state(self.config)
        if not state.values:
            return {"run_id": self.run, "outcome": "created", "input_version": self.task.input_version}
        view = dict(state.values)
        if state.interrupts:
            wait, = state.interrupts
            view.update(wait_id=wait.id, report_id=wait.value["report_id"])
        elif state.next:
            view.update(outcome="pending")
        return view

    def advance(self, response=None):
        view = self.snapshot()
        if response is not None:
            if (not view.get("wait_id") or view["wait_id"] != response["wait_id"]
                    or view["report_id"] != response["report_id"]):
                raise ValueError("Invalid or consumed confirmation")
            signal = Command(resume={view["wait_id"]: response})
        elif view["outcome"] == "created":
            signal = {"run_id": self.run, "goal": self.task.goal,
                      "input_version": self.task.input_version, "remaining": self.task.budget,
                      "observations": []}
        elif view["outcome"] == "pending":
            signal = None
        else:
            return view
        self.graph.invoke(signal, self.config, durability="sync")
        return self.snapshot()

    def trace(self):
        return [{"next": list(s.next), "step": s.metadata.get("step"),
                 "remaining": s.values.get("remaining"), "outcome": s.values.get("outcome")}
                for s in reversed(list(self.graph.get_state_history(self.config)))]
