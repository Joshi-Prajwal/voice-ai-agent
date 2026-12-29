"""Run the five PostgreSQL acceptance checks against the Compose services."""

import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import sql
from pymongo import MongoClient

from app.db import postgres
from app.db.seed import reset_demo_data, seed
from app.schemas import BookingResult


@pytest.fixture
def demo(monkeypatch):
    schema_name = f"test_postgres_{uuid4().hex}"
    schema = sql.Identifier(schema_name)
    schema_file = Path(__file__).resolve().parents[1] / "app/db/schema.sql"
    with postgres.connect() as admin:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            monkeypatch.setenv("PGOPTIONS", f"-c search_path={schema_name} -c statement_timeout=10000")
            with postgres.connect() as connection:
                connection.execute(schema_file.read_text(encoding="utf-8"))
                assert seed(connection)
                india_tomorrow = connection.execute(
                    "SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date + 1"
                ).fetchone()[0]
            yield india_tomorrow
        finally:
            admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))


def test_schedule_has_ten_visits_and_two_full_slots(demo):
    rows = postgres.get_schedule(demo)
    occupancy = Counter(row.slot_id for row in rows)
    assert len(rows) == 10
    assert occupancy == {"09-11": 3, "11-13": 3, "14-16": 2, "16-18": 2}
    assert postgres.free_slots(demo) == ["14-16", "16-18"]
    print(f"1. Schedule: {len(rows)} visits. Slot occupancy: {dict(sorted(occupancy.items()))}")


def test_simultaneous_bookings_allow_only_one_winner(demo):
    initial = [row for row in postgres.get_schedule(demo) if row.slot_id == "09-11"]
    first, second = initial[:2]
    ready = Barrier(2, timeout=5)

    def book(visit_id):
        ready.wait()
        return postgres.move_visit(visit_id, "14-16", "Customer asked to move")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, (first.visit_id, second.visit_id)))

    assert results.count(BookingResult(ok=True, slot_id="14-16")) == 1
    assert results.count(BookingResult(ok=False, reason="slot full")) == 1
    by_visit = {row.visit_id: row for row in postgres.get_schedule(demo)}
    contested = [row for row in by_visit.values() if row.technician == "Vikram Kumar" and row.slot_id == "14-16"]
    assert len(contested) == 1
    for old_booking, result in zip((first, second), results, strict=True):
        if result.ok:
            assert contested[0].visit_id == old_booking.visit_id
        else:
            assert by_visit[old_booking.visit_id] == old_booking
    print(f"2. Simultaneous bookings: {sum(result.ok for result in results)} succeeded, "
          f"{sum(not result.ok for result in results)} rejected. Contested slot: {len(contested)} booking.")


def test_move_to_a_full_slot_keeps_the_old_booking(demo):
    rows = postgres.get_schedule(demo)
    original = next(row for row in rows if row.technician == "Vikram Kumar" and row.slot_id == "16-18")
    result = postgres.move_visit(original.visit_id, "09-11", "Customer asked to move")
    assert result == BookingResult(ok=False, reason="slot full")
    assert postgres.get_schedule(demo) == rows
    print(f"3. Move to full slot: ok={result.ok}, reason={result.reason!r}. "
          f"Old booking unchanged: {original.technician}, {original.slot_id}.")

    other = next(row for row in rows if row.technician == "Arun Rao" and row.slot_id == "14-16")
    postgres.set_schedule_status(other.visit_id, "released", "Customer cancelled")
    assert postgres.move_visit(original.visit_id, "14-16", "Customer asked to move") == BookingResult(
        ok=True, slot_id="14-16",
    )
    moved = next(row for row in postgres.get_schedule(demo) if row.visit_id == original.visit_id)
    assert (moved.technician_id, moved.status, moved.reason) == (
        original.technician_id, "confirmed", "Customer asked to move",
    )


def test_waitlist_fills_matching_slots_once(demo):
    first = postgres.fill_waitlist(demo)
    assert [(placement.customer_name, placement.slot_id) for placement in first] == [
        ("Kavya Bhat", "14-16"), ("Omar Khan", "16-18"),
    ]
    repeated = postgres.fill_waitlist(demo)
    assert repeated == []

    visit = next(row for row in postgres.get_schedule(demo) if row.slot_id == "09-11")
    postgres.set_schedule_status(visit.visit_id, "held", "Waiting for staff")
    assert postgres.free_slots(demo) == []
    postgres.set_schedule_status(visit.visit_id, "released", "Customer cancelled")
    ready = Barrier(2, timeout=5)

    def fill():
        ready.wait()
        return postgres.fill_waitlist(demo)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fills = [pool.submit(fill), pool.submit(fill)]
        after_release = [placement for attempt in fills for placement in attempt.result()]
    assert [(placement.customer_name, placement.slot_id) for placement in after_release] == [("Riya Bose", "09-11")]
    assert postgres.fill_waitlist(demo) == []

    bookings = {row.visit_id: row for row in postgres.get_schedule(demo)}
    for placement in first + after_release:
        assert bookings[placement.visit_id].status == "tentative"
        assert postgres.get_visit(placement.visit_id).source == "waiting_list"
    with postgres.connect() as connection:
        counts = connection.execute("SELECT status, count(*) FROM waiting_list GROUP BY status").fetchall()
    assert dict(counts) == {"placed": 3, "waiting": 1}
    print(f"4. First fill: {len(first)} ({', '.join(placement.slot_id for placement in first)}). "
          f"Second fill: {len(repeated)}. Two concurrent fills after release: "
          f"{after_release[0].customer_name} at {after_release[0].slot_id} once.")


def test_reset_clears_saved_calls_and_reseeds_for_tomorrow_in_india(demo, monkeypatch):
    mongo_name = f"test_postgres_{uuid4().hex}"
    monkeypatch.setenv("MONGO_DB", mongo_name)
    with postgres.connect() as connection:
        india, west = connection.execute("""
            SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'Asia/Kolkata')::date,
                   (CURRENT_TIMESTAMP AT TIME ZONE 'Pacific/Pago_Pago')::date
        """).fetchone()
    # Force the session's tomorrow to differ from tomorrow in India at any hour.
    zone = "Pacific/Kiritimati" if india == west else "Pacific/Pago_Pago"
    monkeypatch.setenv("PGOPTIONS", f"{os.environ['PGOPTIONS']} -c timezone={zone}")

    baseline = postgres.get_schedule(demo)
    original_visit = postgres.get_visit(baseline[0].visit_id)
    postgres.update_visit(original_visit.id, problem="not cooling", landmark="near temple",
                          requested_date=demo + timedelta(days=1), status="rescheduled")
    postgres.set_do_not_call(original_visit.customer_id)
    postgres.save_call_response(original_visit.id, 1, "7", "wrong_key")
    changed_visit = postgres.get_visit(original_visit.id)
    assert (changed_visit.problem, changed_visit.landmark, changed_visit.requested_date,
            changed_visit.status, changed_visit.do_not_call) == (
        "not cooling", "near temple", demo + timedelta(days=1), "rescheduled", True,
    )
    assert len(postgres.fill_waitlist(demo)) == 2

    checkpoint_tables = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
    with postgres.connect() as connection:
        connection.autocommit = True
        PostgresSaver(connection).setup()
        connection.execute("INSERT INTO checkpoints (thread_id, checkpoint_id, checkpoint) VALUES ('test', 'c1', '{}')")
        connection.execute("INSERT INTO checkpoint_blobs (thread_id, channel, version, type) VALUES ('test', 'a', '1', 'json')")
        connection.execute("""
            INSERT INTO checkpoint_writes (thread_id, checkpoint_id, task_id, idx, channel, blob)
            VALUES ('test', 'c1', 'task', 0, 'a', ''::bytea)
        """)
        assert connection.execute("SELECT attempt, key_pressed, outcome FROM call_responses").fetchall() == [
            (1, "7", "wrong_key"),
        ]
        migrations_before = connection.execute("SELECT count(*) FROM checkpoint_migrations").fetchone()[0]
        assert migrations_before > 0

    collections = ("transcripts", "extractions", "decisions")
    with MongoClient("127.0.0.1", int(os.getenv("MONGO_PORT") or "27017"), timeoutMS=5000) as mongo:
        database = mongo[mongo_name]
        try:
            for collection in collections:
                database[collection].insert_one({"thread_id": "test"})

            reset_demo_data()

            with postgres.connect() as connection:
                expected, session_tomorrow = connection.execute("""
                    SELECT (min(added_at) AT TIME ZONE 'Asia/Kolkata')::date + 1,
                           min(added_at)::date + 1
                    FROM waiting_list
                """).fetchone()
                assert expected != session_tomorrow
                assert connection.execute("SELECT DISTINCT visit_date FROM schedule").fetchall() == [(expected,)]
                assert connection.execute("SELECT count(*) FROM waiting_list WHERE status = 'waiting'").fetchone()[0] == 4
                for table in (*checkpoint_tables, "call_responses"):
                    count = connection.execute(sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(table))).fetchone()[0]
                    assert count == 0, table
                assert connection.execute("SELECT count(*) FROM checkpoint_migrations").fetchone()[0] == migrations_before
            reset_schedule = postgres.get_schedule(expected)
            assert reset_schedule == baseline
            assert postgres.get_visit(original_visit.id) == original_visit
            for collection in collections:
                assert database[collection].count_documents({}) == 0
        finally:
            mongo.drop_database(mongo_name)

    print(f"5. Reset: {len(reset_schedule)} visits, 4 waiting customers, 0 call responses, "
          f"0 checkpoint rows, 0 MongoDB documents. Kolkata tomorrow: {expected} (session tomorrow: {session_tomorrow}).")
