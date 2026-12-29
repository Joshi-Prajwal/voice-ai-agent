"""Isolate live checks from the demo data used by the frontend."""

import os
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from psycopg import sql
from pymongo import MongoClient

from app.db import postgres


@contextmanager
def isolated_demo():
    name = f"voice_ai_check_{uuid4().hex}"
    schema = sql.Identifier(name)
    ddl = Path(__file__).resolve().parents[1] / "app/db/schema.sql"
    with postgres.connect() as admin, MongoClient(
        "127.0.0.1", int(os.getenv("MONGO_PORT") or "27017"), timeoutMS=5000,
    ) as mongo:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
        try:
            with patch.dict(os.environ, {"PGOPTIONS": f"-c search_path={name}", "MONGO_DB": name,
                                         "APP_ENV": "development", "SIMULATE_LLM_FAILURE": "false"}):
                with postgres.connect() as connection:
                    connection.execute(ddl.read_text(encoding="utf-8"))
                yield mongo[name]
        finally:
            try:
                admin.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))
            finally:
                mongo.drop_database(name)


def reset(client) -> None:
    if client.post("/demo/reset").status_code != 200:
        raise RuntimeError("Demo reset did not succeed.")
