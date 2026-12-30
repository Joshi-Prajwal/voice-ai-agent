"""Exercise the two tools through an actual stdio subprocess using disposable data."""

import asyncio
import os
import socket
import sys
from pathlib import Path

from mcp import Client, StdioServerParameters

from app.db import postgres
from app.db.seed import seed
from scripts.demo import isolated_demo


def _server(**overrides):
    env = {key: value for key, value in os.environ.items() if key.startswith(("POSTGRES_", "MONGO_"))}
    env["PGOPTIONS"] = os.environ["PGOPTIONS"] + " -c default_transaction_read_only=on"
    return StdioServerParameters(
        command=sys.executable, args=["-m", "mcp_server.server"],
        cwd=Path(__file__).resolve().parents[1], env={**env, **overrides},
    )


def test_stdio_tools_only_read_the_isolated_schedule_and_open_cases():
    async def check_tools():
        async with Client(_server()) as client:
            tools = (await client.list_tools()).tools
            assert sorted(tool.name for tool in tools) == ["get_human_cases", "get_schedule"]
            assert all(tool.annotations.read_only_hint and not tool.input_schema["properties"] for tool in tools)
            print("tools/list", [tool.name for tool in tools])
            schedule = await client.call_tool("get_schedule")
            cases = await client.call_tool("get_human_cases")
            assert not schedule.is_error and not cases.is_error
            for result in (schedule, cases):
                assert "private-test" not in result.model_dump_json()

            visits = schedule.structured_content
            assert set(visits) == {"1", "2", "3"}
            assert [[row["visit_id"] for row in visits[key]] for key in ("1", "2", "3")] == [
                [1, 2, 3, 4], [5, 6, 7], [8, 9, 10],
            ]
            assert all(set(row) == {"visit_id", "slot_id", "status"} for rows in visits.values() for row in rows)
            assert cases.structured_content == {"result": [
                {"visit_id": 3, "priority": "high"}, {"visit_id": 1, "priority": "normal"},
            ]}
            print("get_schedule", visits)
            print("get_human_cases", cases.structured_content)

    with isolated_demo() as database:
        with postgres.connect() as connection:
            assert seed(connection)
            connection.execute("UPDATE schedule SET reason = 'private-test' WHERE visit_id = 1")
        database.decisions.insert_many([
            {"thread_id": f"private-test-{visit}", "visit_id": visit, "priority": priority,
             "human_status": status, "sent_to_human": True, "reason": "private-test"}
            for visit, priority, status in [(1, "normal", "open"), (2, "high", "resolved"), (3, "high", "open")]
        ])
        before = list(database.decisions.find())
        indexes = database.decisions.index_information()
        asyncio.run(check_tools())
        assert database.decisions.index_information() == indexes
        assert list(database.decisions.find()) == before


def test_stdio_reports_unavailable_databases():
    async def check_errors(port):
        async with Client(_server(POSTGRES_HOST="127.0.0.1", POSTGRES_PORT=port, MONGO_PORT=port)) as client:
            for name, database in [("get_schedule", "PostgreSQL"), ("get_human_cases", "MongoDB")]:
                result = await client.call_tool(name)
                assert result.is_error and result.structured_content is None
                message = result.content[0].text
                assert f"{database} is unavailable" in message
                assert "127.0.0.1" not in message and port not in message
                print(name, message)

    with isolated_demo(), socket.socket() as unused:
        unused.bind(("127.0.0.1", 0))
        asyncio.run(check_errors(str(unused.getsockname()[1])))
