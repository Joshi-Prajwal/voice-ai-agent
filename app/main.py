"""FastAPI entry point for the checkpointed call graph."""

from contextlib import asynccontextmanager, contextmanager
from typing import get_args
from uuid import uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from langgraph.checkpoint.postgres import PostgresSaver
from langgraph.types import Command
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool, PoolTimeout
from pymongo.errors import PyMongoError
from starlette.datastructures import Headers

from app.agents.decision import place_waiting_customers
from app.config import CORS_ORIGINS, demo_reset_enabled, postgres_options, tomorrow
from app.db import mongo, postgres
from app.db.seed import reset_demo_data
from app.graph.build import build_graph
from app.schemas import (
    CallInputReply, CallInputRequest, HumanCase, HumanResolveRequest, Placement,
    ScheduleRow, Slot, StartCallReply, StartCallRequest, Visit, WaitingCustomer,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    options = postgres_options()
    with ConnectionPool(
        kwargs={**options, "autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        min_size=1, max_size=8, timeout=10, open=False,
    ) as pool:
        pool.wait(timeout=10)
        checkpointer = PostgresSaver(pool)
        checkpointer.setup()
        app.state.graph = build_graph(checkpointer)
        yield


class _JsonCorsMiddleware(CORSMiddleware):
    def preflight_response(self, request_headers: Headers):
        response = super().preflight_response(request_headers)
        if response.status_code == 400:
            headers = {name: value for name, value in response.headers.items()
                       if name not in ("content-type", "content-length")}
            return JSONResponse(status_code=400, content={"detail": "This browser request is not allowed."}, headers=headers)
        return response


app = FastAPI(lifespan=lifespan)
app.add_middleware(_JsonCorsMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["GET", "POST"],
                   allow_headers=["Content-Type"])


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, error: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "The request is missing a required field or has an invalid value."})


@app.exception_handler(psycopg.Error)
@app.exception_handler(PoolTimeout)
@app.exception_handler(PyMongoError)
async def database_unavailable(request: Request, error: Exception):
    return JSONResponse(status_code=503, content={"detail": "Service is not available. Try again."})


@app.exception_handler(Exception)
async def unexpected_error(request: Request, error: Exception):
    return JSONResponse(status_code=500, content={"detail": "The request could not be completed. Try again."})


@contextmanager
def _lock_call(thread_id: str):
    # Use a separate transaction so the lock also covers checkpoint reads and resumes across workers.
    with postgres.connect() as connection:
        connection.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"voice_ai.call:{thread_id}",))
        yield


def _call_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}}


def _invoke(graph, graph_input, thread_id: str, visit_id: int, name: str) -> dict:
    return graph.invoke(graph_input, {
        **_call_config(thread_id), "run_name": name, "metadata": {"thread_id": thread_id, "visit_id": visit_id},
    })


def _snapshot(graph, thread_id: str):
    snapshot = graph.get_state(_call_config(thread_id))
    if "visit_id" not in snapshot.values:
        raise HTTPException(status_code=404, detail="Call not found.")
    return snapshot


def _pause(interrupts) -> dict:
    return interrupts[0].value if interrupts else {}


def _reply(result: dict, previous_turns: int = 0) -> CallInputReply:
    pause = _pause(result.get("__interrupt__", ()))
    expects = pause.get("expects") if pause.get("type") == "customer_input" else None
    done = expects is None
    return CallInputReply(
        message="\n\n".join(turn["text"] for turn in result["transcript"][previous_turns:] if turn["speaker"] == "agent"),
        done=done, needs_human=pause.get("type") == "human_review", expects=expects,
        outcome=result.get("outcome") if done else None, reason=result.get("decision_reason") if done else None,
    )


@app.post("/calls", response_model=StartCallReply)
def start_call(body: StartCallRequest, request: Request) -> StartCallReply:
    try:
        visit = postgres.get_visit(body.visit_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Visit not found.") from None
    if visit.do_not_call:
        raise HTTPException(status_code=409, detail="This customer asked not to be called.")
    if visit.status == "cancelled":
        raise HTTPException(status_code=409, detail="This visit was cancelled.")
    if visit.status == "needs_human" or any(case.visit_id == visit.id for case in mongo.open_human_cases()):
        raise HTTPException(status_code=409, detail="This visit is waiting for a person to review it.")

    thread_id = str(uuid4())
    reply = _reply(_invoke(request.app.state.graph, {"visit_id": visit.id}, thread_id, visit.id, "voice_call_start"))
    return StartCallReply(thread_id=thread_id, message=reply.message, expects=reply.expects)


@app.post("/calls/{thread_id}/input", response_model=CallInputReply)
def call_input(thread_id: str, body: CallInputRequest, request: Request) -> CallInputReply:
    graph = request.app.state.graph
    with _lock_call(thread_id):
        snapshot = _snapshot(graph, thread_id)
        pause = _pause(snapshot.interrupts)
        if not pause:
            raise HTTPException(status_code=409, detail="This call has ended.")
        if pause.get("type") != "customer_input":
            raise HTTPException(status_code=409, detail="This call is waiting for a person to review it.")
        expected = pause["expects"]
        actual = "key" if body.type == "no_answer" else body.type
        if actual != expected:
            raise HTTPException(status_code=409, detail=f"This call is waiting for {'a key' if expected == 'key' else 'text'}.")
        if body.type == "no_answer" and body.value is not None:
            raise HTTPException(status_code=422, detail="Leave the value empty when there is no answer.")
        if body.type != "no_answer" and (body.value is None or not body.value.strip()):
            raise HTTPException(status_code=422, detail="Enter a key or text before submitting.")
        result = _invoke(graph, Command(resume=body.model_dump()), thread_id, snapshot.values["visit_id"],
                         f"voice_call_{body.type}")
        return _reply(result, len(snapshot.values["transcript"]))


@app.get("/visits", response_model=list[Visit])
def visits() -> list[Visit]:
    return postgres.list_visits()


@app.get("/schedule", response_model=list[ScheduleRow])
def schedule() -> list[ScheduleRow]:
    return postgres.get_schedule(tomorrow())


@app.get("/waiting-list", response_model=list[WaitingCustomer])
def waiting_list() -> list[WaitingCustomer]:
    return postgres.get_waiting_list()


@app.get("/human-cases", response_model=list[HumanCase])
def human_cases() -> list[HumanCase]:
    cases = []
    for case in mongo.open_human_cases():
        try:
            customer_name = postgres.get_visit(case.visit_id).customer_name
        except KeyError:
            continue  # A demo reset can remove the visit while this queue is being read.
        cases.append(case.model_copy(update={"customer_name": customer_name}))
    return cases


@app.post("/human-cases/{thread_id}/resolve")
def resolve_case(thread_id: str, body: HumanResolveRequest, request: Request) -> dict[str, bool]:
    if body.action == "move" and body.slot_id not in get_args(Slot):
        raise HTTPException(status_code=422, detail="Choose a valid slot before moving the visit.")
    graph = request.app.state.graph
    with _lock_call(thread_id):
        snapshot = _snapshot(graph, thread_id)
        if _pause(snapshot.interrupts).get("type") != "human_review":
            raise HTTPException(status_code=409, detail="This call is not waiting for a human decision.")
        result = _invoke(graph, Command(resume=body.model_dump()), thread_id, snapshot.values["visit_id"],
                         f"voice_call_human_{body.action}")
        if _pause(result.get("__interrupt__", ())).get("type") == "human_review":
            detail = "That slot is full. Choose another slot." if result.get("decision_reason") == "slot full" else (
                "The booking could not be moved. Choose another action."
            )
            raise HTTPException(status_code=409, detail=detail)
    return {"ok": True}


@app.post("/day/close")
def close_day() -> dict[str, list[Placement]]:
    return {"placed": place_waiting_customers(tomorrow(), str(uuid4()))}


@app.post("/demo/reset")
def reset_demo() -> dict[str, bool]:
    if not demo_reset_enabled():
        raise HTTPException(status_code=404, detail="Demo reset is unavailable.")
    reset_demo_data()
    return {"ok": True}
