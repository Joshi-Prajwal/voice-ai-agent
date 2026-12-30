"""Exercise the HTTP contract with live mock data and no model calls."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from pymongo.errors import AutoReconnect

from app.config import tomorrow
from app.db import mongo, postgres
from app.main import app
from app.services import llm
from scripts.demo import isolated_demo, reset
from test_calling import _attempts, _schedule, logs
from test_details import FakeChat, reply


@pytest.fixture
def client(logs, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    with TestClient(app) as web:
        yield web


@pytest.fixture
def review_client():
    with isolated_demo(), TestClient(app) as web:
        reset(web)
        yield web


def _start(client, visit_id=2):
    response = client.post("/calls", json={"visit_id": visit_id})
    assert response.status_code == 200
    return response.json()["thread_id"]


def _input(client, thread_id, kind, value=None):
    return client.post(f"/calls/{thread_id}/input", json={"type": kind, "value": value})


def _human(client, thread_id):
    assert _input(client, thread_id, "no_answer").json()["expects"] == "key"
    answer = _input(client, thread_id, "no_answer").json()
    assert answer["done"] and answer["needs_human"] and answer["expects"] is None


def _error(response, status, detail):
    assert response.status_code == status
    assert response.json() == {"detail": detail}


def test_unknown_visit_and_thread_return_404(client):
    _error(client.post("/calls", json={"visit_id": 99999}), 404, "Visit not found.")
    unknown = str(uuid4())
    _error(_input(client, unknown, "key", "1"), 404, "Call not found.")
    _error(client.post(f"/human-cases/{unknown}/resolve", json={"action": "keep"}), 404, "Call not found.")


@pytest.mark.parametrize(("block", "detail"), [
    ("opt-out", "This customer asked not to be called."),
    ("cancelled", "This visit was cancelled."),
    ("needs_human", "This visit is waiting for a person to review it."),
])
def test_start_checks_visit_status(client, block, detail):
    if block == "opt-out":
        postgres.set_do_not_call(postgres.get_visit(2).customer_id)
    else:
        postgres.update_visit(2, status=block)
    _error(client.post("/calls", json={"visit_id": 2}), 409, detail)


def test_wrong_kind_of_input_and_human_action_do_not_advance_customer_pause(client):
    thread = _start(client)
    _error(_input(client, thread, "text", "one"), 409, "This call is waiting for a key.")
    _error(client.post(f"/human-cases/{thread}/resolve", json={"action": "keep"}),
           409, "This call is not waiting for a human decision.")
    assert _attempts(2) == []
    response = _input(client, thread, "key", "1")
    assert response.json()["expects"] == "text"
    _error(_input(client, thread, "key", "1"), 409, "This call is waiting for text.")
    assert _attempts(2) == [(1, "1", "confirmed")]


def test_customer_cannot_resume_a_closed_call(client):
    thread = _start(client)
    response = _input(client, thread, "key", "2")
    assert response.json()["message"] == "Your visit has been cancelled."
    assert response.json()["done"]
    _error(_input(client, thread, "key", "1"), 409, "This call has ended.")


def test_old_call_cannot_hold_a_cancelled_visit(review_client):
    old_call, other_call = _start(review_client), _start(review_client)
    assert _input(review_client, old_call, "no_answer").json()["expects"] == "key"
    assert _input(review_client, other_call, "key", "2").json()["outcome"] == "cancelled"

    _error(_input(review_client, old_call, "no_answer"), 409, "This visit was cancelled.")
    assert postgres.get_visit(2).status == "cancelled" and _schedule(2) == ("released", "11-13")
    assert review_client.get("/human-cases").json() == []


def test_old_call_cannot_act_on_a_slot_that_was_moved(review_client, monkeypatch):
    old_call, other_call = _start(review_client), _start(review_client)
    model = FakeChat([reply(problem="not draining", landmark="near the library", preferred_slot="14-16", slot_clarity="exact")])
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)
    _input(review_client, other_call, "key", "3")
    moved = _input(review_client, other_call, "text", "14-16, it will not drain, near the library")
    assert moved.json()["outcome"] == "confirmed" and _schedule(2) == ("confirmed", "14-16")

    _error(_input(review_client, old_call, "key", "2"), 409, "The booking has changed. Start a new call.")
    assert postgres.get_visit(2).status == "confirmed" and _schedule(2) == ("confirmed", "14-16")


def test_cannot_start_a_call_after_the_visit_was_released_for_a_future_date(review_client, monkeypatch):
    thread = _start(review_client)
    future = tomorrow() + timedelta(days=2)
    model = FakeChat([reply(problem="not draining", landmark="near the library", preferred_date=future)])
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)
    _input(review_client, thread, "key", "3")
    moved = _input(review_client, thread, "text", f"Come on {future.isoformat()}, it will not drain, near the library")
    assert moved.json()["outcome"] == "rescheduled" and _schedule(2) == ("released", "11-13")

    _error(review_client.post("/calls", json={"visit_id": 2}), 409, "This visit has no active booking.")


def test_call_retry_finishes_a_cancel_after_postgres_recovers(review_client, monkeypatch):
    thread = _start(review_client)
    with monkeypatch.context() as fault:
        def offline(_day):
            raise psycopg.OperationalError("temporary test disconnect")

        fault.setattr(postgres, "count_uncalled_visits", offline)
        _error(_input(review_client, thread, "key", "2"), 503, "Service is not available. Try again.")

    _error(_input(review_client, thread, "key", "1"), 409, "Retry the previous reply first.")
    response = _input(review_client, thread, "key", "2")
    assert response.status_code == 200 and response.json()["outcome"] == "cancelled"
    assert response.json()["message"] == "Your visit has been cancelled."
    assert _attempts(2) == [(1, "2", "cancelled")]


def test_handoff_is_retried_when_the_ticket_database_recovers(review_client, monkeypatch):
    thread = _start(review_client)
    assert _input(review_client, thread, "no_answer").json()["expects"] == "key"
    with monkeypatch.context() as fault:
        def offline(_database):
            raise AutoReconnect("temporary test disconnect")

        fault.setattr(mongo, "_decisions", offline)
        _error(_input(review_client, thread, "no_answer"), 503, "Service is not available. Try again.")
        _error(review_client.get("/human-cases"), 503, "Service is not available. Try again.")
    assert review_client.get("/human-cases").json() == []

    response = _input(review_client, thread, "no_answer")
    assert response.status_code == 200 and response.json()["needs_human"]
    assert response.json()["message"] == "Our team will review your visit."
    assert _attempts(2) == [(1, None, "no_answer"), (2, None, "no_answer")]
    case, = review_client.get("/human-cases").json()
    assert case["thread_id"] == thread and _schedule(2) == ("held", "11-13")


def test_resolution_can_retry_when_mongo_fails_to_close_the_ticket(review_client, monkeypatch):
    thread = _start(review_client)
    _human(review_client, thread)
    endpoint = f"/human-cases/{thread}/resolve"
    with monkeypatch.context() as fault:
        def offline(_database):
            raise AutoReconnect("temporary test disconnect")

        fault.setattr(mongo, "_decisions", offline)
        _error(review_client.post(endpoint, json={"action": "release"}), 503, "Service is not available. Try again.")
    assert review_client.get("/human-cases").json()[0]["thread_id"] == thread
    assert _schedule(2) == ("released", "11-13")
    assert review_client.post(endpoint, json={"action": "release"}).json() == {"ok": True}
    assert review_client.get("/human-cases").json() == []


@pytest.mark.parametrize(("visit_id", "speech", "warning"), [
    (2, "The gas cylinder is leaking", "do not touch switches or plugs"),
    (1, "गैस सिलेंडर लीक हो रहा है", "स्विच या प्लग न छुएँ"),
    (2, "The oven caught fire", "only if it is safe"),
])
def test_reported_gas_leak_or_fire_uses_the_urgent_path(review_client, monkeypatch, visit_id, speech, warning):
    model = FakeChat([RuntimeError("Gemini is down")])
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)
    thread = _start(review_client, visit_id)
    _input(review_client, thread, "key", "1")
    response = _input(review_client, thread, "text", speech)
    assert response.json()["needs_human"] and warning in response.json()["message"]
    assert model.calls == []
    case, = review_client.get("/human-cases").json()
    assert case["thread_id"] == thread and case["priority"] == "high"


def test_reset_waits_for_a_call_already_processing_a_reply(review_client, monkeypatch):
    entered_model, release_model, reset_finished = Event(), Event(), Event()

    class DelayedModel(FakeChat):
        def invoke(self, messages):
            entered_model.set()
            assert release_model.wait(10)
            return super().invoke(messages)

    model = DelayedModel([reply(
        problem="not draining", landmark="near the library", preferred_slot="14-16", slot_clarity="exact",
    )])
    monkeypatch.setattr(llm, "get_chat_model", lambda: model)
    thread = _start(review_client)
    _input(review_client, thread, "key", "3")

    def reset_during_call():
        try:
            return review_client.post("/demo/reset")
        finally:
            reset_finished.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        call = pool.submit(_input, review_client, thread, "text", "14-16 please. It will not drain. I am near the library.")
        assert entered_model.wait(5)
        ongoing_reset = pool.submit(reset_during_call)
        try:
            assert not reset_finished.wait(1)
        finally:
            release_model.set()
        assert call.result().json()["outcome"] == "confirmed"
        assert ongoing_reset.result().json() == {"ok": True}

    assert _schedule(2) == ("booked", "11-13") and postgres.get_visit(2).status == "booked"
    _error(_input(review_client, thread, "key", "1"), 404, "Call not found.")


def test_human_cases_include_customer_and_validate_move(client):
    thread = _start(client)
    _human(client, thread)
    _error(_input(client, thread, "key", "2"), 409, "This call is waiting for a person to review it.")
    case, = client.get("/human-cases").json()
    assert case["thread_id"] == thread and case["customer_name"] == "Kabir Shah"
    endpoint = f"/human-cases/{thread}/resolve"
    for payload in ({"action": "move"}, {"action": "move", "slot_id": "10-12"}):
        _error(client.post(endpoint, json=payload), 422, "Choose a valid slot before moving the visit.")
    _error(client.post(endpoint, json={"action": "move", "slot_id": "09-11"}),
           409, "That slot is full. Choose another slot.")
    assert _schedule(2) == ("held", "11-13")
    assert client.get("/human-cases").json()[0]["thread_id"] == thread
    assert client.post(endpoint, json={"action": "move", "slot_id": "14-16"}).json() == {"ok": True}
    assert _schedule(2) == ("confirmed", "14-16") and client.get("/human-cases").json() == []


def test_validation_and_database_errors_are_readable_strings(client, monkeypatch):
    bad = client.post("/calls", json={"visit_id": {"untrusted": "do not echo"}})
    _error(bad, 422, "The request is missing a required field or has an invalid value.")
    thread = _start(client)
    _error(_input(client, thread, "key"), 422, "Enter a key or text before submitting.")
    _error(_input(client, thread, "no_answer", "5"), 422, "Leave the value empty when there is no answer.")

    def broken():
        raise psycopg.OperationalError("private connection information")

    monkeypatch.setattr(postgres, "list_visits", broken)
    _error(client.get("/visits"), 503, "Service is not available. Try again.")


def test_simultaneous_keys_recheck_the_checkpoint_after_the_first_reply(client):
    thread = _start(client)
    barrier = Barrier(2, timeout=5)

    def confirm():
        barrier.wait()
        return _input(client, thread, "key", "1")

    with ThreadPoolExecutor(max_workers=2) as pool:
        requests = [pool.submit(confirm), pool.submit(confirm)]
        responses = sorted((response.result() for response in requests), key=lambda response: response.status_code)

    assert responses[0].json()["expects"] == "text"
    _error(responses[1], 409, "This call is waiting for text.")
    assert _attempts(2) == [(1, "1", "confirmed")]
    print(f"Simultaneous keypad inputs: {[response.status_code for response in responses]}; one saved attempt.")


def test_handoff_reply_joins_all_new_agent_turns(client):
    thread = _start(client)
    assert _input(client, thread, "key", "1").json()["expects"] == "text"
    reply = _input(client, thread, "text", "Gas smell from the gas stove").json()
    assert reply["needs_human"] and reply["done"]
    warning, handoff = reply["message"].split("\n\n")
    assert "do not touch switches or plugs" in warning
    assert handoff == "Our team will review your visit."


def test_schedule_waiting_list_day_close_and_reset(client, logs, monkeypatch):
    assert len(client.get("/visits").json()) == len(client.get("/schedule").json()) == 10
    assert len(client.get("/waiting-list").json()) == 4
    placements = client.post("/day/close").json()["placed"]
    assert {placement["slot_id"] for placement in placements} == {"14-16", "16-18"}
    assert client.post("/day/close").json() == {"placed": []}
    assert logs.decisions.count_documents({"action": "fill_waitlist"}) == 2
    thread = _start(client)
    assert client.post("/demo/reset").json() == {"ok": True}
    assert len(client.get("/schedule").json()) == 10 and len(client.get("/waiting-list").json()) == 4
    _error(_input(client, thread, "key", "1"), 404, "Call not found.")
    monkeypatch.setenv("APP_ENV", "production")
    _error(client.post("/demo/reset"), 404, "Demo reset is unavailable.")


@pytest.mark.parametrize("origin", ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:5174"])
def test_cors_only_allows_the_two_frontend_origins(client, origin):
    response = client.options("/calls", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                                 "Access-Control-Request-Headers": "content-type"})
    if origin.endswith(":5173"):
        assert response.status_code == 200 and response.headers["access-control-allow-origin"] == origin
    else:
        _error(response, 400, "This browser request is not allowed.")
        assert "access-control-allow-origin" not in response.headers
