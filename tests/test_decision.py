"""Verify schedule decisions and automatic waitlist placement in PostgreSQL."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app.agents.decision import finish_call
from app.db import mongo, postgres
from test_calling import _pause, _schedule, logs
from test_details import detail_call, reply, text


def _known_details():
    return reply(problem="Not cooling", landmark="Near the library")


def _slot(slot):
    return reply(preferred_slot=slot, slot_clarity="exact")


def test_full_slot_preserves_booking_then_moves_to_a_free_slot(logs, detail_call):
    graph, config, state, _ = detail_call(
        _slot("09-11"), _slot("14-16"), reply(problem="Not cooling"), reply(landmark="Near the library"), key="3",
    )
    assert _pause(state)["message"] == "What day or time works for you instead?"
    original = _schedule(2)
    state = text(graph, config, state, "09-11 please")
    assert _pause(state)["message"] == "09-11 is full. Would 14-16 or 16-18 suit you?"
    assert _schedule(2) == original == ("booked", "11-13")
    assert logs.decisions.find_one({"action": "offer_slots"})["reason"] == "09-11 is full; offered 14-16, 16-18."
    print(f"3. Full 09-11: offered {state['offered_slots']}; original booking remained {original}.")

    state = text(graph, config, state, "14-16 works")
    assert _pause(state)["message"] == "What is the problem with the appliance?"
    state = text(graph, config, state, "Not cooling")
    assert _pause(state)["message"] == "What is a nearby landmark?"
    assert _schedule(2) == original
    state = text(graph, config, state, "Near the library")
    assert state["outcome"] == "confirmed" and _schedule(2) == ("confirmed", "14-16")
    assert "14-16" in state["transcript"][-1]["text"]
    assert postgres.get_visit(2).problem == "Not cooling" and postgres.get_visit(2).landmark == "Near the library"
    assert logs.decisions.find_one({"action": "move_visit"})["reason"] == state["decision_reason"]


def test_two_full_choices_keep_the_original_slot_held(detail_call):
    graph, config, state, _ = detail_call(_known_details(), _slot("09-11"), _slot("11-13"), visit_id=3, key="3")
    state = text(graph, config, state, "Not cooling. Near the library.")
    state = text(graph, config, state, "09-11")
    assert _schedule(3) == ("booked", "14-16")
    state = text(graph, config, state, "11-13")
    assert _pause(state)["type"] == "human_review" and state["full_slot_count"] == 2
    assert _schedule(3) == ("held", "14-16")
    assert mongo.open_human_cases()[0].agent == "decision"


def test_full_with_no_alternatives_goes_to_human_immediately(detail_call):
    graph, config, state, _ = detail_call(_known_details(), _slot("09-11"), key="3")
    assert len(postgres.fill_waitlist(datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1))) == 2
    state = text(graph, config, state, "Not cooling. Near the library.")
    state = text(graph, config, state, "09-11")
    assert state["full_slot_count"] == 1 and _pause(state)["type"] == "human_review"
    assert _schedule(2) == ("held", "11-13")


def test_another_day_is_recorded_and_releases_the_original_slot(logs, detail_call):
    later = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=3)
    graph, config, state, _ = detail_call(_known_details(), reply(preferred_date=later), key="3")
    state = text(graph, config, state, "Not cooling. Near the library.")
    state = text(graph, config, state, f"Can you come on {later.isoformat()}?")
    assert state["outcome"] == "rescheduled" and not state.get("__interrupt__")
    assert _schedule(2) == ("released", "11-13")
    visit = postgres.get_visit(2)
    assert (visit.status, visit.requested_date) == ("rescheduled", later)
    assert later.isoformat() in state["transcript"][-1]["text"]
    assert logs.decisions.find_one({"action": "new_date"})["reason"] == state["decision_reason"]


def test_today_then_past_date_gets_one_retry(detail_call):
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    graph, config, state, _ = detail_call(reply(preferred_date=today), reply(preferred_date=today - timedelta(days=1)), key="3")
    state = text(graph, config, state, "Today please")
    assert "tomorrow onward" in _pause(state)["message"] and _schedule(2) == ("booked", "11-13")
    state = text(graph, config, state, "Yesterday instead")
    assert _pause(state)["type"] == "human_review" and state["invalid_date_count"] == 2
    assert _schedule(2) == ("held", "11-13") and postgres.get_visit(2).requested_date is None


def test_invalid_date_does_not_override_a_later_valid_time(detail_call):
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    graph, config, state, _ = detail_call(_known_details(), reply(preferred_date=today), _slot("14-16"), key="3")
    state = text(graph, config, state, "Not cooling. Near the library.")
    state = text(graph, config, state, "Today please")
    state = text(graph, config, state, "14-16 works")
    assert state["outcome"] == "confirmed" and _schedule(2) == ("confirmed", "14-16")


@pytest.mark.parametrize(("spoken_reply", "expected"), [
    ("Cancel my visit", {"Amit Sethi", "Kavya Bhat", "Omar Khan"}),
    ("There is smoke", {"Kavya Bhat", "Omar Khan"}),
])
def test_last_ended_or_handed_over_call_fills_waitlist_once(logs, detail_call, spoken_reply, expected):
    tomorrow = datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)
    assert [waiting.customer_name for waiting in postgres.get_waiting_list()] == [
        "Riya Bose", "Amit Sethi", "Kavya Bhat", "Omar Khan",
    ]
    assert postgres.count_uncalled_visits(tomorrow) == 10
    for row in postgres.get_schedule(tomorrow):
        if row.visit_id != 2:
            postgres.save_call_response(row.visit_id, 1, "1", "confirmed")
            postgres.update_visit(row.visit_id, status="confirmed")
            postgres.set_schedule_status(row.visit_id, "confirmed", "Customer confirmed")
    assert postgres.count_uncalled_visits(tomorrow) == 1

    graph, config, state, _ = detail_call(reply(intent="cancel"))
    assert postgres.count_uncalled_visits(tomorrow) == 0
    assert finish_call(state) == {} and len(postgres.get_waiting_list()) == 4
    state = text(graph, config, state, spoken_reply)
    placed = {row.customer for row in postgres.get_schedule(tomorrow) if row.status == "tentative"}
    assert placed == expected
    assert set(waiting.customer_name for waiting in postgres.get_waiting_list()) == {
        "Riya Bose", "Amit Sethi", "Kavya Bhat", "Omar Khan",
    } - expected
    assert logs.decisions.count_documents({"action": "fill_waitlist"}) == len(expected)
    assert finish_call(state) == {}
    assert logs.decisions.count_documents({"action": "fill_waitlist"}) == len(expected)
