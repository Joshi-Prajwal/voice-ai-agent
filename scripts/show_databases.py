"""Show the demo data without modifying either database."""

import json
import os
from pathlib import Path

import psycopg
from pymongo import MongoClient
from pymongo.errors import PyMongoError

from app.db import postgres


_PLAN = Path(__file__).resolve().parents[1] / "BUILD_PLAN.md"
_OPEN_CASES = {"sent_to_human": True, "human_status": "open"}


def _demo_query() -> str:
    plan = _PLAN.read_text(encoding="utf-8")
    section = plan.partition("\n## 7. ")[2].partition("\n## 8. ")[0]
    after_heading = section.partition("**Demo query:**")[2]
    query, fence, _ = after_heading.partition("```sql\n")[2].partition("\n```")
    if not query or not fence:
        raise ValueError("The PostgreSQL demo query was not found in BUILD_PLAN.md.")
    return query


def _table(headers: list[str], rows: list[tuple]) -> None:
    if not rows:
        print("(0 rows)")
        return
    cells = [headers, *[["-" if value is None else " ".join(str(value).split()) for value in row] for row in rows]]
    widths = [max(map(len, column)) for column in zip(*cells, strict=True)]
    print(" | ".join(cell.ljust(width) for cell, width in zip(headers, widths, strict=True)).rstrip())
    print("-+-".join("-" * width for width in widths))
    for row in cells[1:]:
        print(" | ".join(cell.ljust(width) for cell, width in zip(row, widths, strict=True)).rstrip())
    unit = "row" if len(rows) == 1 else "rows"
    print(f"({len(rows)} {unit})")


def _show_postgres(query: str) -> None:
    with postgres.connect() as connection:
        connection.read_only = True
        connection.execute("SET LOCAL TIME ZONE 'Asia/Kolkata'")
        print("1. PostgreSQL tables and columns")
        columns = connection.execute("""
            SELECT table_name, string_agg(column_name || ' ' || data_type, ', ' ORDER BY ordinal_position)
            FROM information_schema.columns
            WHERE table_schema = current_schema()
            GROUP BY table_name
            ORDER BY table_name
        """).fetchall()
        for table, fields in columns:
            print(f"  {table}: {fields}")

        print("\nUnique index that prevents double booking")
        index = connection.execute("""
            SELECT indexdef FROM pg_indexes
            WHERE schemaname = current_schema() AND tablename = 'schedule'
              AND indexname = 'one_booking_per_technician_slot'
        """).fetchone()
        print(index[0] if index else "The double-booking index is missing.")

        print("\n2. Tomorrow's schedule query")
        print(query)
        print("\nResult")
        cursor = connection.execute(query)
        _table([column.name for column in cursor.description], cursor.fetchall())


def _show_mongo() -> None:
    with MongoClient("127.0.0.1", int(os.getenv("MONGO_PORT") or "27017"), timeoutMS=5000) as client:
        database = client[os.getenv("MONGO_DB") or "voice_ai"]
        print("\n3. One saved call record")
        transcript = database.transcripts.find_one(sort=[("created_at", -1), ("_id", -1)], projection={
            "_id": 0, "thread_id": 1, "visit_id": 1, "turns.speaker": 1, "turns.text": 1,
        })
        if transcript is not None:
            print(f"Transcript for visit {transcript['visit_id']} (thread {transcript['thread_id']})")
            for turn in transcript["turns"]:
                print(f"  {turn['speaker']}: {turn['text']}")
        else:
            extraction = database.extractions.find_one(sort=[("created_at", -1), ("_id", -1)], projection={"_id": 0})
            if extraction is not None:
                print("Extraction")
                print(json.dumps(extraction, ensure_ascii=False, indent=2, default=str))
            else:
                print("There are no saved calls yet.")

        print("\n4. Open human cases")
        print(f"db.decisions.find({json.dumps(_OPEN_CASES)})")
        fields = ("visit_id", "agent", "priority", "reason", "human_status")
        cases = database.decisions.find(_OPEN_CASES, dict.fromkeys(fields, 1)).sort(
            [("priority", 1), ("created_at", 1), ("_id", 1)]
        )
        print("\nResult")
        _table(["Visit", "Agent", "Priority", "Reason", "Status"],
               [tuple(case.get(field) for field in fields) for case in cases])


def main() -> int:
    try:
        _show_postgres(_demo_query())
        _show_mongo()
    except (OSError, ValueError, psycopg.Error, PyMongoError) as error:
        print(f"Could not read the demo databases ({type(error).__name__}).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
