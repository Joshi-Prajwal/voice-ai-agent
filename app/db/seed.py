"""Load and reset the demo data."""

import os
from datetime import time
from itertools import count

import psycopg
from psycopg import sql
from pymongo import MongoClient

from app.db.postgres import connect


SLOTS = (
    ("09-11", time(9), time(11)),
    ("11-13", time(11), time(13)),
    ("14-16", time(14), time(16)),
    ("16-18", time(16), time(18)),
)

TECHNICIAN_VISITS = {
    "Arun Rao": (
        ("09-11", "Asha Patel", "hi", "Refrigerator"),
        ("11-13", "Kabir Shah", "en", "Washing machine"),
        ("14-16", "Meera Iyer", "en", "Microwave"),
        ("16-18", "Rohan Das", "hi", "Air conditioner"),
    ),
    "Neha Singh": (
        ("09-11", "Diya Joshi", "hi", "Water purifier"),
        ("11-13", "Ishaan Roy", "en", "Refrigerator"),
        ("14-16", "Tara Nair", "en", "Washing machine"),
    ),
    "Vikram Kumar": (
        ("09-11", "Anaya Jain", "en", "Air conditioner"),
        ("11-13", "Dev Menon", "hi", "Microwave"),
        ("16-18", "Nisha Verma", "hi", "Water purifier"),
    ),
}

WAITING_CUSTOMERS = (
    ("09-11", "Riya Bose", "en", "Refrigerator"),
    ("11-13", "Amit Sethi", "hi", "Washing machine"),
    ("14-16", "Kavya Bhat", "en", "Air conditioner"),
    ("16-18", "Omar Khan", "hi", "Microwave"),
)

_DEMO_TABLES = ("call_responses", "schedule", "waiting_list", "visits", "slots", "technicians", "customers")
_CHECKPOINT_TABLES = ["checkpoints", "checkpoint_blobs", "checkpoint_writes"]
_MONGO_COLLECTIONS = ("transcripts", "extractions", "decisions")


def insert_customer(cursor: psycopg.Cursor, number: int, name: str, language: str) -> int:
    # These placeholder numbers use an invalid subscriber number.
    cursor.execute(
        "INSERT INTO customers (name, phone, language) VALUES (%s, %s, %s) RETURNING id",
        (name, f"+9100000000{number:02d}", language),
    )
    return cursor.fetchone()[0]


def seed(connection: psycopg.Connection) -> bool:
    """Seed the demo in one transaction and return False if data already exists."""
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute("SET LOCAL TIME ZONE 'Asia/Kolkata'")
        cursor.execute(
            "LOCK TABLE customers, technicians, slots, visits, waiting_list, schedule "
            "IN SHARE ROW EXCLUSIVE MODE"
        )
        cursor.execute(
            """
            SELECT EXISTS (SELECT 1 FROM customers)
                OR EXISTS (SELECT 1 FROM technicians)
                OR EXISTS (SELECT 1 FROM slots)
            """
        )
        if cursor.fetchone()[0]:
            return False

        cursor.execute("SELECT CURRENT_DATE + 1")
        visit_date = cursor.fetchone()[0]
        cursor.executemany(
            "INSERT INTO slots (id, start_time, end_time) VALUES (%s, %s, %s)",
            SLOTS,
        )

        customer_numbers = count(1)
        for technician, visits in TECHNICIAN_VISITS.items():
            cursor.execute("INSERT INTO technicians (name) VALUES (%s) RETURNING id", (technician,))
            technician_id = cursor.fetchone()[0]
            for slot_id, customer, language, appliance in visits:
                customer_id = insert_customer(cursor, next(customer_numbers), customer, language)
                cursor.execute(
                    "INSERT INTO visits (customer_id, appliance) VALUES (%s, %s) RETURNING id",
                    (customer_id, appliance),
                )
                visit_id = cursor.fetchone()[0]
                cursor.execute(
                    """
                    INSERT INTO schedule (visit_id, technician_id, visit_date, slot_id, status)
                    VALUES (%s, %s, %s, %s, 'booked')
                    """,
                    (visit_id, technician_id, visit_date, slot_id),
                )

        for slot_id, customer, language, appliance in WAITING_CUSTOMERS:
            customer_id = insert_customer(cursor, next(customer_numbers), customer, language)
            cursor.execute(
                "INSERT INTO waiting_list (customer_id, appliance, preferred_slot) VALUES (%s, %s, %s)",
                (customer_id, appliance, slot_id),
            )
    return True


def reset_demo_data() -> None:
    """Rebuild the demo schedule and remove saved calls and documents."""
    with connect() as connection, MongoClient(
        "127.0.0.1", int(os.getenv("MONGO_PORT") or "27017"), timeoutMS=5000
    ) as mongo:
        # A reset must finish outside any in-flight call turn that can write to these tables.
        connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(current_schema() || ':voice_ai.demo', 0))")
        mongo.admin.command("ping")
        checkpoints = connection.execute(
            "SELECT tablename FROM pg_tables WHERE schemaname = current_schema() AND tablename = ANY(%s)",
            (_CHECKPOINT_TABLES,),
        ).fetchall()
        tables = (*_DEMO_TABLES, *(name for (name,) in checkpoints))
        connection.execute(
            sql.SQL("TRUNCATE {} RESTART IDENTITY").format(sql.SQL(", ").join(map(sql.Identifier, tables)))
        )
        seed(connection)

        # PostgreSQL commits only after the MongoDB deletions succeed. A retry can repeat the deletions.
        database = mongo[os.getenv("MONGO_DB") or "voice_ai"]
        for collection in _MONGO_COLLECTIONS:
            database[collection].delete_many({})


def main() -> None:
    try:
        with connect() as connection:
            if not seed(connection):
                raise SystemExit("Demo seed skipped: the database already contains data.")
    except psycopg.OperationalError:
        raise SystemExit("Could not reach PostgreSQL. Check that the Compose service is healthy.") from None

    visit_count = sum(len(visits) for visits in TECHNICIAN_VISITS.values())
    print(
        f"Seeded {len(TECHNICIAN_VISITS)} technicians, {len(SLOTS)} slots, "
        f"{visit_count} visits, and {len(WAITING_CUSTOMERS)} waiting customers."
    )


if __name__ == "__main__":
    main()
