"""Wire the calling, detail, and decision nodes to their checkpointer."""

from langgraph.graph import END, START, StateGraph

from app.agents import calling, decision, detail
from app.graph import routing
from app.graph.state import GraphState


def build_graph(checkpointer):
    graph = StateGraph(GraphState)
    graph.add_node(calling.start_call)
    graph.add_node(calling.play_menu)
    graph.add_node(calling.listen_key)
    graph.add_node(calling.handle_key)
    graph.add_node(detail.ask_details)
    graph.add_node(detail.listen_text)
    graph.add_node(detail.understand)
    graph.add_node(detail.answer_service_question)
    graph.add_node(decision.decide)
    graph.add_node(decision.finish_call)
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
    graph.add_edge("ask_details", "listen_text")
    graph.add_edge("listen_text", "understand")
    graph.add_conditional_edges("understand", routing.route_detail, {
        "ask": "ask_details", "question": "answer_service_question", "decide": "decide",
        "cancel": "cancel_visit", "handoff": "create_ticket",
    })
    graph.add_conditional_edges("answer_service_question", routing.route_detail, {
        "answered": "listen_text", "handoff": "create_ticket",
    })
    graph.add_conditional_edges("decide", routing.route_detail, {
        "ask": "ask_details", "handoff": "create_ticket", "done": "finish_call",
    })
    graph.add_edge("cancel_visit", "finish_call")
    graph.add_edge("create_ticket", "finish_call")
    graph.add_conditional_edges("finish_call", routing.route_finish, {"human_review": "human_review", "done": END})
    graph.add_edge("human_review", "apply_human_decision")
    graph.add_conditional_edges(
        "apply_human_decision", routing.route_human_result, ["human_review", "finish_call"],
    )
    return graph.compile(checkpointer=checkpointer)
