"""Choose the next node from the call state."""

from app.graph.state import GraphState


def route_start(state: GraphState) -> str:
    return "create_ticket" if state["handoff_reason"] else "play_menu"


def route_key(state: GraphState) -> str:
    if state["menu_choice"] == "cancel":
        return "cancel_visit"
    if state["menu_choice"] in ("confirm", "reschedule"):
        return "ask_details"
    if state["wrong_key_count"] >= 3 or state["no_answer_count"] >= 2:
        return "create_ticket"
    return "play_menu"


def route_human_result(state: GraphState) -> str:
    return "human_review" if state["outcome"] == "needs_human" else "finish_call"


def route_detail(state: GraphState) -> str:
    return state["detail_result"]


def route_finish(state: GraphState) -> str:
    return "human_review" if state["outcome"] == "needs_human" else "done"
