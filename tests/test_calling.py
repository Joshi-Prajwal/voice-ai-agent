"""Exercise the model-free calling graph with live call logs."""

import os
from pathlib import Path
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg import sql
from pydantic import ValidationError
from pymongo import MongoClient

from app.db import mongo, postgres
from app.db.seed import seed
from app.graph.build import build_graph


_MENU = "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
_HINDI_MENU = "कल की विज़िट की पुष्टि के लिए 1 दबाएँ, रद्द करने के लिए 2 और समय बदलने के लिए 3 दबाएँ।"


@pytest.fixture
def logs(monkeypatch):
    name = f"test_calling_{uuid4().hex}"
    schema = sql.Identifier(name)
    monkeypatch.setenv("LANGSMITH_TRACING", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.setenv("MONGO_DB", name)
    with postgres.connect() as admin, MongoClient(
        "127.0.0.1", int(os.getenv("MONGO_PORT") or "27017"), timeoutMS=5000,
    ) as client:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            monkeypatch.setenv("PGOPTIONS", f"-c search_path={name} -c statement_timeout=10000")
            with postgres.connect() as connection:
                ddl = Path(__file__).resolve().parents[1] / "app/db/schema.sql"
                connection.execute(ddl.read_text(encoding="utf-8"))
                assert seed(connection)
            yield client[name]
        finally:
            try:
                admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
            finally:
                client.drop_database(name)


def _begin(graph, visit_id):
    config = {"configurable": {"thread_id": uuid4().hex}}
    return config, graph.invoke({"visit_id": visit_id}, config)


def _pause(result):
    (waiting,) = result["__interrupt__"]
    return waiting.value


def _respond(graph, config, result, value):
    expected = "customer_input" if "type" in value else "human_review"
    assert _pause(result)["type"] == expected
    return graph.invoke(Command(resume=value), config)


def _attempts(visit_id):
    with postgres.connect() as connection:
        return connection.execute(
            "SELECT attempt, key_pressed, outcome FROM call_responses WHERE visit_id = %s ORDER BY attempt, id",
            (visit_id,),
        ).fetchall()


def _schedule(visit_id):
    with postgres.connect() as connection:
        return connection.execute("SELECT status, slot_id FROM schedule WHERE visit_id = %s", (visit_id,)).fetchone()


def _assert_handoff(logs, result, visit_id, slot_id, reason):
    assert _pause(result) == {"type": "human_review", "reason": reason}
    assert postgres.get_visit(visit_id).status == "needs_human"
    assert _schedule(visit_id) == ("held", slot_id)
    cases = mongo.open_human_cases()
    assert [(case.thread_id, case.visit_id, case.reason) for case in cases] == [(result["thread_id"], visit_id, reason)]
    assert logs.transcripts.find_one({"thread_id": result["thread_id"]})["turns"] == result["transcript"]


@pytest.mark.parametrize(
    ("key", "visit_id", "choice", "response", "message", "visit_status", "schedule_status"),
    [
        ("1", 2, "confirm", "confirmed", "Thanks, a few quick questions. What is the problem?", "booked", "booked"),
        ("2", 1, "cancel", "cancelled", "आपकी विज़िट रद्द कर दी गई है।", "cancelled", "released"),
        ("3", 2, "reschedule", "reschedule", "What day or time works for you instead?", "booked", "booked"),
    ],
)
def test_menu_keys(logs, key, visit_id, choice, response, message, visit_status, schedule_status):
    graph = build_graph(InMemorySaver())
    config, result = _begin(graph, visit_id)
    assert _pause(result)["message"] == (_HINDI_MENU if key == "2" else _MENU)
    if key == "1":
        with pytest.raises(ValidationError):
            graph.invoke(Command(resume={"type": "text", "value": "1"}), config)
        assert graph.get_state(config).next == ("listen_key",)
        assert _attempts(visit_id) == []
    result = _respond(graph, config, result, {"type": "key", "value": key})

    assert result["menu_choice"] == choice
    assert result["transcript"][-1]["text"] == message
    assert _attempts(visit_id) == [(1, key, response)]
    assert postgres.get_visit(visit_id).status == visit_status
    assert _schedule(visit_id)[0] == schedule_status
    if key == "2":
        assert not result.get("__interrupt__") and result["outcome"] == "cancelled"
        assert logs.transcripts.find_one({"thread_id": result["thread_id"]})["turns"] == result["transcript"]
    else:
        assert result["outcome"] is None
        assert _pause(result) == {"type": "customer_input", "expects": "text", "message": message}
        assert logs.transcripts.find_one({"thread_id": result["thread_id"]}) is None
    print(f"1. Key {key}: {message} | call row={response}, visit={visit_status}, slot={schedule_status}")


def test_three_wrong_keys_create_one_ticket(logs):
    graph = build_graph(InMemorySaver())
    config, result = _begin(graph, 2)
    for attempt in range(1, 4):
        result = _respond(graph, config, result, {"type": "key", "value": "7"})
        if attempt < 3:
            assert _pause(result)["message"] == f"That key isn't one of the options. {_MENU}"

    assert result["wrong_key_count"] == 3
    assert _attempts(2) == [(attempt, "7", "wrong_key") for attempt in range(1, 4)]
    _assert_handoff(logs, result, 2, "11-13", "Three wrong keys pressed.")
    print("2. 7, 7, 7: 3 wrong_key rows, menu repeated twice, held slot, 1 open case.")


def _no_answer_handoff(graph):
    config, result = _begin(graph, 2)
    result = _respond(graph, config, result, {"type": "no_answer"})
    assert _pause(result)["message"] == f"We didn't get a response. {_MENU}"
    return config, _respond(graph, config, result, {"type": "no_answer"})


def test_two_no_answers_create_one_ticket(logs):
    _, result = _no_answer_handoff(build_graph(InMemorySaver()))
    assert result["no_answer_count"] == 2
    assert _attempts(2) == [(1, None, "no_answer"), (2, None, "no_answer")]
    _assert_handoff(logs, result, 2, "11-13", "No answer after two attempts.")
    print("3. No answer twice: 2 no_answer rows with NULL keys, held slot, 1 open case.")


def test_human_keep_resumes_without_creating_a_second_ticket(logs):
    graph = build_graph(InMemorySaver())
    config, result = _no_answer_handoff(graph)
    thread_id = result["thread_id"]
    ticket = logs.decisions.find_one({"thread_id": thread_id})

    with pytest.raises(ValidationError):
        graph.invoke(Command(resume={"type": "key", "value": "1"}), config)
    assert graph.get_state(config).next == ("human_review",)
    assert _attempts(2) == [(1, None, "no_answer"), (2, None, "no_answer")]
    result = _respond(graph, config, result, {"action": "keep"})

    assert result["outcome"] == "confirmed"
    assert not result.get("__interrupt__")
    assert postgres.get_visit(2).status == "confirmed"
    assert _schedule(2) == ("confirmed", "11-13")
    assert logs.decisions.count_documents({"thread_id": thread_id, "sent_to_human": True}) == 1
    assert logs.decisions.find_one({"_id": ticket["_id"]})["human_status"] == "resolved"
    assert mongo.open_human_cases() == []
    print("4. Human keep: visit and slot confirmed, 1 ticket total, 0 open cases.")


def test_do_not_call_hands_off_without_playing_menu(logs):
    postgres.set_do_not_call(postgres.get_visit(1).customer_id)
    _, result = _begin(build_graph(InMemorySaver()), 1)
    _assert_handoff(logs, result, 1, "09-11", "Customer asked not to be called.")
    assert result["transcript"] == []
    assert _attempts(1) == []
    print("5. Do-not-call: 0 menu turns, 0 attempt rows, 1 open case.")


def test_postgres_checkpoint_resumes_after_graph_and_connection_rebuild(logs):
    with postgres.connect() as first_connection:
        first_connection.autocommit = True
        saver = PostgresSaver(first_connection)
        saver.setup()
        graph = build_graph(saver)
        config, result = _begin(graph, 2)
        result = _respond(graph, config, result, {"type": "key", "value": "7"})
        assert result["wrong_key_count"] == 1

    with postgres.connect() as second_connection:
        second_connection.autocommit = True
        rebuilt = build_graph(PostgresSaver(second_connection))
        assert rebuilt.get_state(config).next == ("listen_key",)
        result = _respond(rebuilt, config, result, {"type": "key", "value": "3"})

    assert result["outcome"] is None and _pause(result)["expects"] == "text"
    assert result["wrong_key_count"] == 1
    assert _attempts(2) == [(1, "7", "wrong_key"), (2, "3", "reschedule")]
    assert result["thread_id"] == config["configurable"]["thread_id"]
    assert logs.transcripts.count_documents({"thread_id": result["thread_id"]}) == 0
    print("6. Rebuilt graph on a new PostgreSQL connection: same thread resumed; attempts 1=wrong_key and 2=reschedule.")


def test_human_full_slot_pauses_again_then_moves(logs):
    graph = build_graph(InMemorySaver())
    config, result = _no_answer_handoff(graph)
    result = _respond(graph, config, result, {"action": "move", "slot_id": "09-11"})
    assert _pause(result) == {"type": "human_review", "reason": "slot full"}
    assert _schedule(2) == ("held", "11-13")
    assert postgres.get_visit(2).status == "needs_human"
    assert len(mongo.open_human_cases()) == 1

    result = _respond(graph, config, result, {"action": "move", "slot_id": "14-16"})
    assert result["outcome"] == "rescheduled"
    assert _schedule(2) == ("confirmed", "14-16")
    assert postgres.get_visit(2).status == "rescheduled"
    assert mongo.open_human_cases() == []
    assert logs.decisions.count_documents({"thread_id": result["thread_id"], "sent_to_human": True}) == 1
    assert logs.decisions.count_documents({"thread_id": result["thread_id"], "action": "human_move"}) == 1


def test_human_release_cancels_and_frees_the_slot(logs):
    graph = build_graph(InMemorySaver())
    config, result = _no_answer_handoff(graph)
    result = _respond(graph, config, result, {"action": "release"})
    assert result["outcome"] == "cancelled"
    assert _schedule(2) == ("released", "11-13")
    assert postgres.get_visit(2).status == "cancelled"
    assert mongo.open_human_cases() == []
    assert logs.decisions.find_one({"thread_id": result["thread_id"]})["human_status"] == "resolved"
