"""Apply scheduling rules and fill the waiting list after calls finish."""

from datetime import date

from app.agents.detail import missing_detail
from app.db import mongo, postgres
from app.graph.state import GraphState, handoff
from app.schemas import Placement
from app.services.messages import customer_message, transcript_turn


def _record(state: GraphState, action: str, reason: str) -> None:
    mongo.save_decision(state["thread_id"], state["visit_id"], "decision", action, reason, False, "normal")


def _finish(state: GraphState, action: str, outcome: str, reason: str, message: str, **values: str) -> dict:
    _record(state, action, reason)
    return {"detail_result": "done", "outcome": outcome, "decision_reason": reason,
            "transcript": [transcript_turn("agent", customer_message(message, state["language"], **values))]}


def _offer_after_full(state: GraphState, visit_date: date, slot: str) -> dict:
    free = postgres.free_slots(visit_date)
    count = state["full_slot_count"] + 1
    if count >= 2 or not free:
        reason = (f"{slot} is full; two full slots were requested." if count >= 2 else
                  f"{slot} is full; no alternative slots are available.")
        message = "no_slots" if not free else "full_slot_review"
        text = customer_message(message, state["language"], slot_id=slot)
        return {"full_slot_count": count, **handoff(reason, "decision", message_sent=bool(free)),
                "transcript": [transcript_turn("agent", text)]}

    reason = f"{slot} is full; offered {', '.join(free)}."
    _record(state, "offer_slots", reason)
    return {"full_slot_count": count, "offered_slots": free, "needs_new_time": True,
            "detail_result": "ask", "prompt": "full_slot", "decision_reason": reason}


def _reject_date(state: GraphState, requested: date) -> dict:
    count = state["invalid_date_count"] + 1
    if count >= 2:
        return {"invalid_date_count": count, **handoff("Customer asked for today or a past date twice.", "decision")}
    reason = f"{requested.isoformat()} is earlier than tomorrow; asked for a new date."
    _record(state, "retry_date", reason)
    details = {field: value for field, value in state["details"].items() if field != "preferred_date"}
    return {"invalid_date_count": count, "details": details, "needs_new_time": True, "prompt": "invalid_date",
            "decision_reason": reason, "detail_result": "ask"}


def decide(state: GraphState) -> dict:
    visit_id = state["visit_id"]
    visit_date = date.fromisoformat(state["visit_date"])
    date_text = state["details"].get("preferred_date")
    requested = date.fromisoformat(date_text) if date_text else visit_date
    slot = state["details"].get("preferred_slot")

    if requested < visit_date:
        return _reject_date(state, requested)

    if missing_detail(state) in ("problem", "landmark"):
        if requested == visit_date and slot and slot != state["current_slot"] and slot not in postgres.free_slots(visit_date):
            return _offer_after_full(state, visit_date, slot)
        return {"detail_result": "ask"}

    if requested > visit_date:
        reason = f"Rescheduled to {requested.isoformat()}; original slot released."
        postgres.update_visit(visit_id, status="rescheduled", requested_date=requested)
        postgres.set_schedule_status(visit_id, "released", reason)
        return _finish(state, "new_date", "rescheduled", reason, "requested_date", date=requested.isoformat())

    if not slot:
        return {"detail_result": "ask", "prompt": "new_time", "needs_new_time": True}

    if slot == state["current_slot"]:
        reason = "Confirmed by customer; original slot kept."
        postgres.set_schedule_status(visit_id, "confirmed", reason)
        action = "keep_slot"
    else:
        reason = f"Moved to {slot} as requested; booking confirmed."
        result = postgres.move_visit(visit_id, slot, reason)
        if not result.ok:
            if result.reason == "slot full":
                return _offer_after_full(state, visit_date, slot)
            return handoff("The booking could not be moved; team review is needed.", "decision")
        action = "move_visit"

    postgres.update_visit(visit_id, status="confirmed", requested_date=None)
    return _finish(state, action, "confirmed", reason, "confirmed_slot", slot_id=slot)


def finish_call(state: GraphState) -> dict:
    mongo.save_transcript(state["thread_id"], state["visit_id"], state["transcript"])
    visit_date = date.fromisoformat(state["visit_date"])
    if postgres.count_uncalled_visits(visit_date):
        return {}
    # A saved keypad attempt alone does not mean the customer has finished choosing a time.
    if any(row.status == "booked" for row in postgres.get_schedule(visit_date)):
        return {}
    place_waiting_customers(visit_date, state["thread_id"])
    return {}


def place_waiting_customers(visit_date: date, thread_id: str) -> list[Placement]:
    placements = postgres.fill_waitlist(visit_date)
    for placement in placements:
        reason = f"Filled from waiting list: {placement.customer_name}, waiting longest for {placement.slot_id}."
        mongo.save_decision(thread_id, placement.visit_id, "decision", "fill_waitlist", reason, False, "normal")
    return placements
