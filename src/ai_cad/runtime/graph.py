from functools import partial

from langgraph.graph import END, START, StateGraph

from ai_cad.agent.nodes import decide
from ai_cad.contracts import Execute, State
from ai_cad.workflow.nodes import evaluate, operate


def compile_graph(call: Execute):
    engineering = StateGraph(State)
    engineering.add_node("operate", partial(operate, call=call))
    engineering.add_node("evaluate", evaluate)
    engineering.add_edge(START, "operate")
    engineering.add_edge("operate", "evaluate")
    engineering.add_edge("evaluate", END)

    agent = StateGraph(State)
    agent.add_node("decide", partial(decide, call=call))
    agent.add_node("engineering", engineering.compile())
    agent.add_edge(START, "decide")
    agent.add_conditional_edges("decide", lambda s: "engineering" if s["outcome"] == "requested" else END)
    agent.add_conditional_edges("engineering", lambda s: "decide" if s["outcome"] == "observed" else END)
    return agent.compile()
