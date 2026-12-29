"""Local server and PostgreSQL configuration."""

import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv


_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"
CORS_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")


def postgres_options() -> dict[str, str | int]:
    load_dotenv(_ENV_FILE)
    return {
        "host": os.getenv("POSTGRES_HOST") or "127.0.0.1",
        "port": os.getenv("POSTGRES_PORT") or "5433",
        "dbname": os.getenv("POSTGRES_DB") or "voice_ai",
        "user": os.getenv("POSTGRES_USER") or "voice_ai",
        "password": os.getenv("POSTGRES_PASSWORD") or "voice_ai_dev",
        "connect_timeout": 5,
    }


def tomorrow() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=1)


def demo_reset_enabled() -> bool:
    return (os.getenv("APP_ENV") or "development").lower() == "development"
