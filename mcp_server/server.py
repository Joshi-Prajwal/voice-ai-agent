"""Read-only views of the service schedule and staff queue over MCP stdio."""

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


class ScheduledVisit(BaseModel):
    visit_id: int
    slot_id: Slot
    status: ScheduleStatus


class OpenCase(BaseModel):
    visit_id: int
    priority: Literal["high", "normal"]


@server.tool(annotations=READ_ONLY)
def get_schedule() -> dict[str, list[ScheduledVisit]]:
    """List tomorrow's visits in Asia/Kolkata, grouped by technician ID and ordered by slot."""
    try:
        rows = postgres.get_schedule(tomorrow())
    except psycopg.Error:
        raise ToolError("PostgreSQL is unavailable. Check the postgres service and retry.") from None

    schedule = {}
    for row in rows:
        visit = ScheduledVisit(visit_id=row.visit_id, slot_id=row.slot_id, status=row.status)
        schedule.setdefault(str(row.technician_id), []).append(visit)
    return schedule


@server.tool(annotations=READ_ONLY)
def get_human_cases() -> list[OpenCase]:
    """List open cases by visit ID and priority, urgent first and oldest first within each priority."""
    # open_human_cases() creates indexes. Use its connection and filter without the index setup.
    try:
        with mongo._database(required=True) as database:
            cases = database.decisions.find(mongo._OPEN_CASE, {"_id": 0, "visit_id": 1, "priority": 1})
            cases = cases.sort([("priority", 1), ("created_at", 1), ("_id", 1)])
            return [OpenCase.model_validate(case) for case in cases]
    except PyMongoError:
        raise ToolError("MongoDB is unavailable. Check the mongo service and retry.") from None


if __name__ == "__main__":
    server.run(transport="stdio")
