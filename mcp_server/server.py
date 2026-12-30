"""Read-only views of the service schedule and staff queue over MCP stdio."""

import re
from typing import Literal

import psycopg
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel
from pymongo.errors import PyMongoError

from app.config import tomorrow
from app.db import mongo, postgres
from app.schemas import ScheduleStatus, Slot


server = MCPServer("Voice AI visits")
READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)

# Free text can contain contact details or identifiers even with a restricted field list.
_PRIVATE_TEXT = re.compile(
    r"\b(?:thread[_ -]?id|(?:\w+_)?api[_ -]?key|key|access[_ -]?token|password)\s*[:=]\s*\S+|"
    r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b|"
    r"\b(?:AIza|ls[vps]2_|sk-)[\w-]+|"
    r"\+?\d(?:[\s().-]*\d){9,}",
    re.IGNORECASE,
)


def _public_text(value: str) -> str:
    return _PRIVATE_TEXT.sub("[redacted]", value)


class ScheduledVisit(BaseModel):
    visit_id: int
    customer_name: str
    appliance: str
    slot_id: Slot
    status: ScheduleStatus
    reason: str | None


class OpenCase(BaseModel):
    visit_id: int
    customer_name: str | None
    appliance: str | None
    priority: Literal["high", "normal"]
    reason: str


@server.tool(annotations=READ_ONLY)
def get_schedule() -> dict[str, list[ScheduledVisit]]:
    """List tomorrow's visits in Asia/Kolkata, grouped by technician name and ordered by slot."""
    try:
        rows = postgres.get_schedule(tomorrow())
    except psycopg.Error:
        raise ToolError("PostgreSQL is unavailable. Check the postgres service and retry.") from None

    schedule = {}
    for row in rows:
        visit = ScheduledVisit(
            visit_id=row.visit_id, customer_name=_public_text(row.customer), appliance=_public_text(row.appliance),
            slot_id=row.slot_id, status=row.status, reason=_public_text(row.reason) if row.reason else None,
        )
        schedule.setdefault(_public_text(row.technician), []).append(visit)
    return schedule


@server.tool(annotations=READ_ONLY)
def get_human_cases() -> list[OpenCase]:
    """List open cases with customer, appliance and reason, urgent first and oldest first within each priority."""
    # open_human_cases() creates indexes. Use its connection and filter without the index setup.
    try:
        with mongo._database(required=True) as database:
            fields = {"_id": 0, "visit_id": 1, "priority": 1, "reason": 1}
            cursor = database.decisions.find(mongo._OPEN_CASE, fields)
            cases = list(cursor.sort([("priority", 1), ("created_at", 1), ("_id", 1)]))
    except PyMongoError:
        raise ToolError("MongoDB is unavailable. Check the mongo service and retry.") from None

    if not cases:
        return []
    try:
        visits = {visit.id: visit for visit in postgres.list_visits()}
    except psycopg.Error:
        raise ToolError("PostgreSQL is unavailable. Check the postgres service and retry.") from None

    results = []
    for case in cases:
        visit = visits.get(case["visit_id"])
        results.append(OpenCase(
            visit_id=case["visit_id"], priority=case["priority"], reason=_public_text(case["reason"]),
            customer_name=_public_text(visit.customer_name) if visit else None,
            appliance=_public_text(visit.appliance) if visit else None,
        ))
    return results


if __name__ == "__main__":
    server.run(transport="stdio")
