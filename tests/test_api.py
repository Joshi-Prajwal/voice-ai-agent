"""Exercise the HTTP contract with live mock data and no model calls."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.db import postgres
from app.main import app
from test_calling import _attempts, _schedule, logs


@pytest.fixture
def client(logs, monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    with TestClient(app) as web:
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
