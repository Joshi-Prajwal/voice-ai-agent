"""Store call transcripts, extractions, decisions, and human cases in MongoDB."""

import logging
import os
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import DuplicateKeyError, PyMongoError

from app.schemas import HumanCase


_LOGGER = logging.getLogger(__name__)
_OPEN_CASE = {"sent_to_human": True, "human_status": "open"}


@contextmanager
def _database(*, required: bool = False):
    load_dotenv(Path(__file__).resolve().parents[2] / ".env")
    with MongoClient("127.0.0.1", int(os.getenv("MONGO_PORT") or "27017"), timeoutMS=5000) as client:
        try:
            yield client[os.getenv("MONGO_DB") or "voice_ai"]
        except PyMongoError as error:
            if required:
                raise
            _LOGGER.warning("MongoDB call log operation failed (%s)", type(error).__name__)


def _decisions(database):
    decisions = database.decisions
    decisions.create_index("thread_id")
    decisions.create_index([("sent_to_human", 1), ("human_status", 1)])
    decisions.create_index(
        "thread_id", name="one_open_case_per_thread", unique=True, partialFilterExpression=_OPEN_CASE,
    )
    return decisions


def save_transcript(thread_id: str, visit_id: int, turns: list[dict]) -> None:
    with _database() as database:
        transcripts = database.transcripts
        transcripts.create_index("thread_id", unique=True)
        key = {"thread_id": thread_id}
        document = {**key, "visit_id": visit_id, "turns": turns, "created_at": datetime.now(UTC)}
        try:
            transcripts.replace_one(key, document, upsert=True)
        except DuplicateKeyError:
            transcripts.replace_one(key, document)


def save_extraction(thread_id: str, raw_text: str, extracted: dict, model: str) -> None:
    with _database() as database:
        extractions = database.extractions
        extractions.create_index("thread_id")
        extractions.insert_one({
            "thread_id": thread_id, "raw_text": raw_text, "extracted": extracted,
            "model": model, "created_at": datetime.now(UTC),
        })


def save_decision(
    thread_id: str, visit_id: int, agent: str, action: str, reason: str, sent_to_human: bool, priority: str,
) -> None:
    document = {
        "thread_id": thread_id, "visit_id": visit_id, "agent": agent, "action": action, "reason": reason,
        "sent_to_human": sent_to_human, "priority": priority,
        "human_status": "open" if sent_to_human else None, "created_at": datetime.now(UTC),
    }
    with _database(required=sent_to_human) as database:
        decisions = _decisions(database)
        if sent_to_human:
            # A retried handoff has the same open case and keeps its place in the queue.
            try:
                decisions.update_one({"thread_id": thread_id, **_OPEN_CASE}, {"$setOnInsert": document}, upsert=True)
            except DuplicateKeyError:
                pass  # A concurrent handoff already created the case.
        else:
            decisions.insert_one(document)


def open_human_cases() -> list[HumanCase]:
    with _database(required=True) as database:
        documents = _decisions(database).find(_OPEN_CASE).sort([("priority", 1), ("created_at", 1), ("_id", 1)])
        return [HumanCase.model_validate(document) for document in documents]


def close_human_case(thread_id: str) -> None:
    with _database(required=True) as database:
        _decisions(database).update_one(
            {"thread_id": thread_id, **_OPEN_CASE}, {"$set": {"human_status": "resolved"}},
        )
