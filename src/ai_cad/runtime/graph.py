"""Single LangGraph composition point for the agent and the engineering subgraph."""
from functools import partial

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from ai_cad.agent.nodes.decide import decide
from ai_cad.contracts import Execute, State
from ai_cad.workflow.nodes.compare import compare
from ai_cad.workflow.nodes.evaluate import evaluate
from ai_cad.workflow.nodes.operate import operate
from ai_cad.workflow.nodes.review import review


def route(state):
    return {"requested": "engineering", "review": "review"}.get(state["outcome"], END)


def compile_graph(call: Execute, saver, study=None, ready=None):
    def assess(state):
        result = evaluate(state, study=study)
        if (ready and result["outcome"] in ("observed", "next_operation")
                and state["observations"][-1]["result"].get("status") == "trial_ready"
                and ready(state)):
            return {"outcome": "review", "reason": "stage_checks_met",
                    "queue": [], "results": {}, "step": {}}
        return result

    engineering = StateGraph(State)
    engineering.add_node("operate", partial(operate, call=call))
    engineering.add_node("evaluate", assess)
    engineering.add_edge(START, "operate")
    engineering.add_edge("operate", "evaluate")
    engineering.add_conditional_edges("evaluate", lambda s: "operate" if s["outcome"] == "next_operation" else END)

    agent = StateGraph(State)
    agent.add_node("decide", partial(decide, call=call))
    agent.add_node("engineering", engineering.compile())
    agent.add_node("review", partial(review, wait=interrupt))
    agent.add_edge(START, "decide")
    if study:
        def choose(state):
            if state["outcome"] == "review" or (state["outcome"] == "stopped" and state["reason"] == "check_failed"):
                return "compare"
            return route(state)

        agent.add_node("compare", partial(compare, study=study))
        agent.add_conditional_edges("decide", choose)
        agent.add_conditional_edges("compare", route)
    else:
        agent.add_conditional_edges("decide", route)
    agent.add_conditional_edges("engineering", lambda s: "decide" if s["outcome"] == "observed" else route(s))
    agent.add_conditional_edges("review", lambda s: "decide" if s["outcome"] == "revise" else END)
    return agent.compile(checkpointer=saver)
