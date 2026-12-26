"""Single LangGraph composition point for the agent and the engineering subgraph."""
from functools import partial

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from ai_cad.agent.nodes.decide import decide
from ai_cad.contracts import Execute, State
from ai_cad.workflow.nodes.evaluate import evaluate
from ai_cad.workflow.nodes.operate import operate
from ai_cad.workflow.nodes.review import review


def route(state):
    return {"requested": "engineering", "review": "review"}.get(state["outcome"], END)


def compile_graph(call: Execute, saver):
    engineering = StateGraph(State)
    engineering.add_node("operate", partial(operate, call=call))
    engineering.add_node("evaluate", evaluate)
    engineering.add_edge(START, "operate")
    engineering.add_edge("operate", "evaluate")
    engineering.add_conditional_edges("evaluate", lambda s: "operate" if s["outcome"] == "next_operation" else END)

    agent = StateGraph(State)
    agent.add_node("decide", partial(decide, call=call))
    agent.add_node("engineering", engineering.compile())
    agent.add_node("review", partial(review, wait=interrupt))
    agent.add_edge(START, "decide")
    agent.add_conditional_edges("decide", route)
    agent.add_conditional_edges("engineering", lambda s: "decide" if s["outcome"] == "observed" else END)
    agent.add_edge("review", END)
    return agent.compile(checkpointer=saver)
