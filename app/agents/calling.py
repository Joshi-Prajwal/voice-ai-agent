"""Calling nodes for the keypad menu and human review."""

from datetime import UTC, datetime
from typing import Literal, Self

from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt
from pydantic import model_validator

from app.db import mongo, postgres
from app.graph.state import GraphState
from app.schemas import CallInputRequest, HumanResolveRequest, TranscriptTurn
from app.services.messages import customer_message


_DO_NOT_CALL = "Customer asked not to be called."
_MENU_CHOICES = {
    "1": ("confirm", "confirmed"),
    "2": ("cancel", "cancelled"),
    "3": ("reschedule", "reschedule"),
}


class _KeyInput(CallInputRequest):
    type: Literal["key", "no_answer"]

    @model_validator(mode="after")
    def validate_value(self) -> Self:
        if self.type == "key" and self.value is None:
            raise ValueError("A keypad reply requires a key.")
        if self.type == "no_answer" and self.value is not None:
            raise ValueError("No answer cannot include a key.")
        return self


def _agent_turn(text: str) -> dict:
    return TranscriptTurn(speaker="agent", text=text, time=datetime.now(UTC).isoformat()).model_dump()


def _save_transcript(state: GraphState, turns: list[dict]) -> None:
    mongo.save_transcript(state["thread_id"], state["visit_id"], state["transcript"] + turns)


def start_call(state: GraphState, config: RunnableConfig) -> dict:
    visit = postgres.get_visit(state["visit_id"])
    return {
        "thread_id": config["configurable"]["thread_id"],
        "customer_name": visit.customer_name,
        "last_input": None,
        "menu_choice": None,
        "no_answer_count": 0,
        "wrong_key_count": 0,
        "vague_count": 0,
        "transcript": [],
        "details": {},
        "offered_slots": [],
        "outcome": None,
        "handoff_reason": _DO_NOT_CALL if visit.do_not_call else None,
        "decision_reason": None,
    }


def play_menu(state: GraphState) -> dict:
    language = postgres.get_visit(state["visit_id"]).language
    text = customer_message("menu", language)
    if state["outcome"] in ("wrong_key", "no_answer"):
        text = f"{customer_message(state['outcome'], language)} {text}"
    return {"transcript": [_agent_turn(text)]}


def listen_key(state: GraphState) -> dict:
    reply = interrupt(
        {"type": "customer_input", "expects": "key", "message": state["transcript"][-1]["text"]},
        response_schema=_KeyInput,
    )
    return {"last_input": reply.model_dump()}


def handle_key(state: GraphState) -> dict:
    key = state["last_input"].get("value")
    menu_choice, outcome = _MENU_CHOICES.get(key, (None, "no_answer" if key is None else "wrong_key"))
    attempt = state["wrong_key_count"] + state["no_answer_count"] + 1
    postgres.save_call_response(state["visit_id"], attempt, key, outcome)

    updates = {"menu_choice": menu_choice, "outcome": outcome}
    if key is not None:
        updates["transcript"] = [
            TranscriptTurn(speaker="customer", text=key, time=datetime.now(UTC).isoformat()).model_dump(),
        ]
    if outcome == "wrong_key":
        updates["wrong_key_count"] = state["wrong_key_count"] + 1
    if outcome == "no_answer":
        updates["no_answer_count"] = state["no_answer_count"] + 1
    return updates


def ask_details(state: GraphState) -> dict:
    """End at the opening question until the detail agent is available."""
    language = postgres.get_visit(state["visit_id"]).language
    message = "confirm_details" if state["menu_choice"] == "confirm" else "reschedule_details"
    turns = [_agent_turn(customer_message(message, language))]
    _save_transcript(state, turns)
    return {"outcome": "details_pending", "transcript": turns}


def cancel_visit(state: GraphState) -> dict:
    reason = "Customer cancelled the visit."
    visit_id = state["visit_id"]
    postgres.update_visit(visit_id, status="cancelled")
    postgres.set_schedule_status(visit_id, "released", reason)
    turns = [_agent_turn(customer_message("cancelled", postgres.get_visit(visit_id).language))]
    _save_transcript(state, turns)
    return {"outcome": "cancelled", "decision_reason": reason, "transcript": turns}


def create_ticket(state: GraphState) -> dict:
    visit_id = state["visit_id"]
    reason = state["handoff_reason"]
    if reason is None:
        reason = "No answer after two attempts." if state["outcome"] == "no_answer" else "Three wrong keys pressed."
    postgres.set_schedule_status(visit_id, "held", reason)
    postgres.update_visit(visit_id, status="needs_human")
    mongo.save_decision(state["thread_id"], visit_id, "calling", "create_ticket", reason, True, "normal")
    visit = postgres.get_visit(visit_id)
    turns = [] if visit.do_not_call else [_agent_turn(customer_message("handoff", visit.language))]
    _save_transcript(state, turns)
    return {"handoff_reason": reason, "outcome": "needs_human", "transcript": turns}


def human_review(state: GraphState) -> dict:
    reply = interrupt(
        {"type": "human_review", "reason": state["decision_reason"] or state["handoff_reason"]},
        response_schema=HumanResolveRequest,
    )
    return {"last_input": reply.model_dump()}


def apply_human_decision(state: GraphState) -> dict:
    visit_id = state["visit_id"]
    action = state["last_input"]["action"]
    values = {}
    if action == "keep":
        outcome = "confirmed"
        reason = "Human kept the original booking."
        postgres.set_schedule_status(visit_id, "confirmed", reason)
    elif action == "release":
        outcome = "cancelled"
        reason = "Human released the booking."
        postgres.set_schedule_status(visit_id, "released", reason)
    else:
        slot_id = state["last_input"].get("slot_id")
        if not isinstance(slot_id, str) or not slot_id:
            return {"outcome": "needs_human", "decision_reason": "Choose a slot before moving the visit."}
        reason = f"Human moved the visit to {slot_id}."
        result = postgres.move_visit(visit_id, slot_id, reason)
        if not result.ok:
            return {"outcome": "needs_human", "decision_reason": result.reason}
        outcome = "rescheduled"
        values = {"slot_id": slot_id}

    postgres.update_visit(visit_id, status=outcome)
    visit = postgres.get_visit(visit_id)
    turns = [] if visit.do_not_call else [_agent_turn(customer_message(outcome, visit.language, **values))]
    _save_transcript(state, turns)
    mongo.close_human_case(state["thread_id"])
    return {"outcome": outcome, "decision_reason": reason, "transcript": turns}
