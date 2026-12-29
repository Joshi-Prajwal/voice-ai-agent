"""Wire the calling graph to its checkpointer."""

from langgraph.graph import END, START, StateGraph

from app.agents import calling
from app.graph import routing
from app.graph.state import GraphState


def build_graph(checkpointer):
    graph = StateGraph(GraphState)
    graph.add_node(calling.start_call)
    graph.add_node(calling.play_menu)
    graph.add_node(calling.listen_key)
    graph.add_node(calling.handle_key)
    graph.add_node(calling.ask_details)
    graph.add_node(calling.cancel_visit)
    graph.add_node(calling.create_ticket)
    graph.add_node(calling.human_review)
    graph.add_node(calling.apply_human_decision)

    graph.add_edge(START, "start_call")
    graph.add_conditional_edges("start_call", routing.route_start, ["play_menu", "create_ticket"])
    graph.add_edge("play_menu", "listen_key")
    graph.add_edge("listen_key", "handle_key")
    graph.add_conditional_edges(
        "handle_key", routing.route_key, ["play_menu", "cancel_visit", "ask_details", "create_ticket"],
    )
    graph.add_edge("ask_details", END)
    graph.add_edge("cancel_visit", END)
    graph.add_edge("create_ticket", "human_review")
    graph.add_edge("human_review", "apply_human_decision")
    graph.add_conditional_edges(
        "apply_human_decision", routing.route_human_result, {"human_review": "human_review", "done": END},
    )
    return graph.compile(checkpointer=checkpointer)
