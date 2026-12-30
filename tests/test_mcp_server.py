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
                payload = result.model_dump_json()
                for private in ("private-test", "0000000001", "00000 00001", "thread_id", "api_key", "phone"):
                    assert private not in payload.casefold()

            visits = schedule.structured_content
            technicians = ["Arun Rao", "Neha Singh", "Vikram Kumar"]
            assert set(visits) == set(technicians)
            assert [[row["visit_id"] for row in visits[name]] for name in technicians] == [
                [1, 2, 3, 4], [5, 6, 7], [8, 9, 10],
            ]
            assert visits["Arun Rao"][0] == {
                "visit_id": 1, "customer_name": "Asha Patel", "appliance": "Refrigerator",
                "slot_id": "09-11", "status": "held", "reason": "No answer after two attempts.",
            }
            assert visits["Arun Rao"][1]["reason"] is None
            assert visits["Neha Singh"][0]["reason"] == "Follow up. [redacted] [redacted] [redacted]"
            assert cases.structured_content == {"result": [
                {"visit_id": 3, "customer_name": "Meera Iyer", "appliance": "Microwave",
                 "priority": "high", "reason": "Burning smell reported."},
                {"visit_id": 1, "customer_name": "Asha Patel", "appliance": "Refrigerator",
                 "priority": "normal", "reason": "No answer after two attempts. [redacted] [redacted] [redacted]"},
            ]}
            print("get_schedule visit counts", {name: len(rows) for name, rows in visits.items()})
            print("get_schedule first visit for Arun Rao", visits["Arun Rao"][0])
            print("get_human_cases", cases.structured_content)

    with isolated_demo() as database:
        private = "+91 00000 00001 thread_id=private-test-1 API_KEY=private-test-key"
        with postgres.connect() as connection:
            assert seed(connection)
            connection.execute("UPDATE schedule SET status = 'held', reason = 'No answer after two attempts.' WHERE visit_id = 1")
            connection.execute("UPDATE schedule SET reason = %s WHERE visit_id = 5", (f"Follow up. {private}",))
        database.decisions.insert_many([
            {"thread_id": f"private-test-{visit}", "visit_id": visit, "priority": priority,
             "human_status": status, "sent_to_human": True, "reason": reason}
            for visit, priority, status, reason in [
                (1, "normal", "open", f"No answer after two attempts. {private}"),
                (2, "high", "resolved", "Resolved by staff."),
                (3, "high", "open", "Burning smell reported."),
            ]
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

        async with Client(_server(POSTGRES_HOST="127.0.0.1", POSTGRES_PORT=port)) as client:
            result = await client.call_tool("get_human_cases")
            assert result.is_error and "PostgreSQL is unavailable" in result.content[0].text
            print("get_human_cases", result.content[0].text)

    with isolated_demo() as database, socket.socket() as unused:
        database.decisions.insert_one({
            "visit_id": 1, "human_status": "open", "sent_to_human": True, "priority": "normal", "reason": "No answer.",
        })
        unused.bind(("127.0.0.1", 0))
        asyncio.run(check_errors(str(unused.getsockname()[1])))
