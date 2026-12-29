"""Shared data shapes. One idea, one shape, used everywhere. See docs/CONTRACT.md."""
from datetime import date
from typing import Literal, TypedDict, Annotated
import operator

from pydantic import BaseModel

Slot = Literal["09-11", "11-13", "14-16", "16-18"]
CallOutcome = Literal["confirmed", "cancelled", "reschedule", "wrong_key", "no_answer"]
ScheduleStatus = Literal["booked", "confirmed", "held", "tentative", "released"]
VisitStatus = Literal["booked", "confirmed", "cancelled", "rescheduled", "needs_human"]


# ---------- Model output (detail agent) ----------

class VisitDetails(BaseModel):
    """Structured output of the detail agent. Unknown = null, never guessed."""
    intent: Literal["give_details", "not_available", "cancel", "question", "do_not_call", "unclear"]
    appliance: str | None = None
    problem: str | None = None
    landmark: str | None = None
    preferred_date: date | None = None
    preferred_slot: Slot | None = None
    slot_clarity: Literal["exact", "vague", "missing"]
    is_urgent: bool
    question: str | None = None
    language: Literal["en", "hi", "hinglish"]


# ---------- RAG ----------

class RagAnswer(BaseModel):
    """Returned by app/services/rag.py answer_question()."""
    answer_found: bool
    answer: str
    source: str


# ---------- Postgres row / result shapes ----------

class Visit(BaseModel):
    id: int
    customer_id: int
    customer_name: str
    phone: str
    language: str
    do_not_call: bool
    appliance: str
    problem: str | None
    landmark: str | None
    status: VisitStatus
    requested_date: date | None
    source: Literal["booking", "waiting_list"]


class BookingResult(BaseModel):
    """Returned by move_visit(). ok=False means the slot was full (UniqueViolation caught)."""
    ok: bool
    slot_id: str | None = None
    reason: str | None = None


class Placement(BaseModel):
    """One waiting-list customer placed into a freed slot by fill_waitlist()."""
    customer_id: int
    customer_name: str
    visit_id: int
    slot_id: str


class WaitingCustomer(BaseModel):
    customer_id: int
    customer_name: str
    appliance: str
    preferred_slot: Slot | None


class ScheduleRow(BaseModel):
    visit_id: int
    technician_id: int
    technician: str
    slot_id: str
    customer: str
    appliance: str
    status: ScheduleStatus
    reason: str | None


# ---------- MongoDB document shapes ----------

class TranscriptTurn(BaseModel):
    speaker: Literal["customer", "agent"]
    text: str
    time: str  # ISO datetime text


class HumanCase(BaseModel):
    thread_id: str
    visit_id: int
    customer_name: str = ""  # added by the API from PostgreSQL; not stored in MongoDB
    agent: str
    action: str
    reason: str
    sent_to_human: bool
    priority: Literal["normal", "high"]
    human_status: Literal["open", "resolved"]


# ---------- Graph state ----------

class CallState(TypedDict):
    visit_id: int
    customer_name: str
    menu_choice: Literal["confirm", "cancel", "reschedule"] | None
    no_answer_count: int
    wrong_key_count: int
    vague_count: int
    transcript: Annotated[list[dict], operator.add]
    details: dict  # merged VisitDetails fields
    offered_slots: list[str]
    outcome: str | None
    handoff_reason: str | None
    decision_reason: str | None


# ---------- API request / reply bodies ----------

class StartCallRequest(BaseModel):
    visit_id: int


class StartCallReply(BaseModel):
    thread_id: str
    message: str
    expects: Literal["key", "text"] | None = "key"


class CallInputRequest(BaseModel):
    type: Literal["key", "text", "no_answer"]
    value: str | None = None


class CallInputReply(BaseModel):
    message: str
    done: bool
    needs_human: bool = False
    expects: Literal["key", "text"] | None = None  # None when the call has ended
    outcome: str | None = None
    reason: str | None = None


class HumanResolveRequest(BaseModel):
    action: Literal["keep", "release", "move"]
    slot_id: str | None = None
