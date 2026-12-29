"""Verify call logs against an isolated MongoDB database."""

import os
from datetime import datetime
from uuid import uuid4

import pytest
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import AutoReconnect

from app.db import mongo


@pytest.fixture
def logs(monkeypatch):
    load_dotenv()
    name = f"test_mongo_{uuid4().hex}"
    monkeypatch.setenv("MONGO_DB", name)
    with MongoClient("127.0.0.1", int(os.getenv("MONGO_PORT") or "27017"), timeoutMS=5000) as client:
        try:
            yield client[name]
        finally:
            client.drop_database(name)


def test_transcript_is_replaced_and_extraction_is_timestamped(logs):
    menu = {"speaker": "agent", "text": "Press 1", "time": "2026-12-30T10:00:00+05:30"}
    key = {"speaker": "customer", "text": "1", "time": "2026-12-30T10:00:10+05:30"}
    mongo.save_transcript("call-1", 42, [menu])
    mongo.save_transcript("call-1", 42, [menu, key])
    mongo.save_extraction("call-1", "not cooling", {"problem": "not cooling"}, "fake-model")

    assert logs.transcripts.count_documents({}) == 1
    transcript = logs.transcripts.find_one({"thread_id": "call-1"})
    assert (transcript["visit_id"], transcript["turns"]) == (42, [menu, key])
    assert isinstance(transcript["created_at"], datetime)
    extraction = logs.extractions.find_one({"thread_id": "call-1"})
    assert (extraction["raw_text"], extraction["extracted"], extraction["model"]) == (
        "not cooling", {"problem": "not cooling"}, "fake-model",
    )
    assert isinstance(extraction["created_at"], datetime)
    assert logs.transcripts.index_information()["thread_id_1"]["unique"]
    assert "thread_id_1" in logs.extractions.index_information()
    print("Part A: transcript replacement left 1 document; extraction, timestamps, and indexes verified.")


def test_human_case_queue_resolution_and_indexes(logs):
    mongo.save_decision("normal-first", 1, "calling", "create_ticket", "No answer", True, "normal")
    mongo.save_decision("normal-second", 2, "calling", "create_ticket", "Wrong keys", True, "normal")
    mongo.save_decision("urgent", 3, "calling", "create_ticket", "Needs help", True, "high")
    mongo.save_decision("urgent", 3, "calling", "create_ticket", "Needs help", True, "high")
    mongo.save_decision("closed-call", 4, "calling", "cancel_visit", "Cancelled", False, "normal")

    cases = mongo.open_human_cases()
    assert [case.thread_id for case in cases] == ["urgent", "normal-first", "normal-second"]
    assert cases[0].priority == "high"
    assert cases[0].human_status == "open"
    assert logs.decisions.count_documents({"thread_id": "urgent"}) == 1
    assert logs.decisions.find_one({"thread_id": "closed-call"})["human_status"] is None
    assert all(isinstance(document["created_at"], datetime) for document in logs.decisions.find())
    indexes = logs.decisions.index_information()
    assert "thread_id_1" in indexes and "sent_to_human_1_human_status_1" in indexes

    mongo.close_human_case("urgent")
    mongo.close_human_case("urgent")
    assert logs.decisions.find_one({"thread_id": "urgent"})["human_status"] == "resolved"
    assert [case.thread_id for case in mongo.open_human_cases()] == ["normal-first", "normal-second"]
    print("Part A: urgent case sorted first; retry kept 1 ticket; close removed it from the open queue.")


def test_mongo_outage_logs_the_failure_without_raising(monkeypatch, caplog):
    def unavailable(*args, **kwargs):
        raise AutoReconnect("private connection details")

    monkeypatch.setattr("pymongo.collection.Collection.create_index", unavailable)
    mongo.save_transcript("offline", 42, [])
    assert "MongoDB call log operation failed (AutoReconnect)" in caplog.text
    assert "private connection details" not in caplog.text
