"""State for the checkpointed calling graph."""

from typing import Literal

from app.schemas import CallState


class GraphState(CallState):
    thread_id: str
    last_input: dict | None
    language: str
    current_slot: str | None
    visit_date: str
    last_question: str | None
    question_kind: Literal["problem", "landmark", "time"]
    prompt: str | None
    detail_result: str
    reply_count: int
    unclear_count: int
    full_slot_count: int
    invalid_date_count: int
    needs_new_time: bool
    declined_slot: bool
    handoff_agent: str
    handoff_priority: Literal["normal", "high"]
    confirm_on_handoff: bool
    handoff_message_sent: bool


def handoff(reason: str, agent: str, *, priority: Literal["normal", "high"] = "normal", confirm: bool = False,
            message_sent: bool = False) -> dict:
    return {
        "detail_result": "handoff", "handoff_reason": reason, "handoff_agent": agent,
        "handoff_priority": priority, "confirm_on_handoff": confirm, "handoff_message_sent": message_sent,
    }
