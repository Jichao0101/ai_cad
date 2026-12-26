from contextlib import contextmanager
from functools import partial

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from ai_cad.agent.nodes import decide
from ai_cad.contracts import Execute, State
from ai_cad.core.journal import fingerprint
from ai_cad.workflow.nodes import evaluate, operate


def report_id(state):
    return fingerprint({k: state[k] for k in ("run_id", "input_version", "reason", "observations")})


def review(state: State) -> State:
    # This node can restart after an interrupt. Never issue a CAD request here.
    report = report_id(state)
    response = interrupt({"report_id": report, "input_version": state["input_version"]})
    if response["report_id"] != report:
        raise ValueError("Stale report")
    return {"outcome": "accepted" if response["accept"] else "rejected",
            "report_id": report, "approval": response}


def route(state):
    return {"requested": "engineering", "review": "review"}.get(state["outcome"], END)


def compile_graph(call: Execute, saver):
    engineering = StateGraph(State)
    engineering.add_node("operate", partial(operate, call=call))
    engineering.add_node("evaluate", evaluate)
    engineering.add_edge(START, "operate")
    engineering.add_edge("operate", "evaluate")
    engineering.add_edge("evaluate", END)

    agent = StateGraph(State)
    agent.add_node("decide", partial(decide, call=call))
    agent.add_node("engineering", engineering.compile())
    agent.add_node("review", review)
    agent.add_edge(START, "decide")
    agent.add_conditional_edges("decide", route)
    agent.add_conditional_edges("engineering", lambda s: "decide" if s["outcome"] == "observed" else END)
    agent.add_edge("review", END)
    return agent.compile(checkpointer=saver)


@contextmanager
def open_graph(directory, run, task, executor):
    with SqliteSaver.from_conn_string(str(directory / "graph.sqlite")) as saver:
        yield Driver(compile_graph(executor, saver), run, task)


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
