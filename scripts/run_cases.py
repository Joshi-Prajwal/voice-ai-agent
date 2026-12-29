"""Run the eight acceptance cases through the API with real Gemini."""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from time import sleep
from unittest.mock import patch
from zoneinfo import ZoneInfo

import langsmith as ls
from fastapi.testclient import TestClient
from langchain_core.embeddings import Embeddings

from app.config import tomorrow
from app.db import postgres
from app.main import app
from app.services import llm, rag
from scripts.check_details import _status_code
from scripts.check_rag import _rate_limit_delay
from scripts.demo import isolated_demo, reset


_MAX_MODEL_CALLS = 30
_COMMAND = r".\.venv\Scripts\python.exe -X utf8 -m scripts.run_cases"
_REPORT = Path(__file__).resolve().parents[1] / "docs/TEST_RESULTS.md"


class ModelBudget:
    def __init__(self):
        self.used = 0

    def run(self, operation, *args):
        for retry in range(3):
            if self.used >= _MAX_MODEL_CALLS:
                raise RuntimeError("Stopped at the live model request limit.")
            self.used += 1
            try:
                return operation(*args)
            except Exception as error:
                status = _status_code(error)
                delay = _rate_limit_delay(error) if status == 429 else (
                    2 ** retry if status in (408, 500, 502, 503, 504, 529) else None
                )
                if delay is None or retry == 2 or self.used == _MAX_MODEL_CALLS:
                    raise
                print(f"Gemini HTTP {status}. Retrying in {delay:g}s.", flush=True)
                sleep(delay)


class BoundedChat:
    def __init__(self, budget: ModelBudget):
        self.budget = budget
        self.client = llm._chat_model(max_attempts=1)
        self.model = self.client.model

    def with_structured_output(self, schema):
        structured = self.client.with_structured_output(schema)
        return BoundedInvocation(self.budget, structured)


class BoundedInvocation:
    def __init__(self, budget, runnable):
        self.budget = budget
        self.runnable = runnable

    def invoke(self, messages):
        return self.budget.run(self.runnable.invoke, messages)


class BoundedEmbeddings(Embeddings):
    def __init__(self, budget: ModelBudget):
        self.budget = budget
        self.client = llm._embeddings(max_attempts=1)

    def embed_documents(self, texts):
        return self.budget.run(self.client.embed_documents, texts)

    def embed_query(self, text):
        return self.budget.run(self.client.embed_query, text)


@dataclass
class Case:
    number: int
    title: str
    customer: list[str] = field(default_factory=list)
    replies: list[str] = field(default_factory=list)
    database: list[str] = field(default_factory=list)
    reason: str = ""
    passed: bool = False


class Call:
    def __init__(self, client: TestClient, case: Case, visit_id: int = 2):
        self.client = client
        self.case = case
        self.visit_id = visit_id
        started = self._read(client.post("/calls", json={"visit_id": visit_id}))
        self.thread_id = started["thread_id"]

    def _read(self, response, expected: int = 200):
        assert response.status_code == expected, f"Expected HTTP {expected}, got HTTP {response.status_code}."
        body = response.json()
        self.case.replies.append(body.get("message") or body.get("detail") or "(no new agent turns)")
        reason = body.get("reason")
        if reason:
            self.case.reason = reason
        return body

    def send(self, kind: str, value: str | None = None) -> dict:
        self.case.customer.append(value if value is not None else "(no answer)")
        return self._read(self.client.post(f"/calls/{self.thread_id}/input", json={"type": kind, "value": value}))

    def saved(self) -> tuple[str, str, str]:
        visit = postgres.get_visit(self.visit_id)
        with postgres.connect() as database:
            status, slot, reason = database.execute(
                "SELECT status, slot_id, reason FROM schedule WHERE visit_id = %s ORDER BY id DESC LIMIT 1",
                (self.visit_id,),
            ).fetchone()
        self.case.database.append(f"Visit {visit.id} `{visit.status}`; slot `{slot}` `{status}`; do_not_call `{visit.do_not_call}`.")
        if reason:
            self.case.reason = reason
        return visit.status, status, slot

    def attempts(self):
        with postgres.connect() as database:
            rows = database.execute(
                "SELECT attempt, key_pressed, outcome FROM call_responses WHERE visit_id = %s ORDER BY attempt, id",
                (self.visit_id,),
            ).fetchall()
        self.case.database.append(f"Call responses `{rows}`.")
        return rows

    def open_case(self, priority: str) -> None:
        cases = [row for row in self.client.get("/human-cases").json() if row["thread_id"] == self.thread_id]
        assert len(cases) == 1 and cases[0]["priority"] == priority, f"Expected one open {priority} human case."
        self.case.database.append(f"One open human case with `{priority}` priority.")
        self.case.reason = cases[0]["reason"]


def wrong_key(client, case, logs):
    call = Call(client, case)
    for press in range(1, 4):
        reply = call.send("key", "7")
        assert call.attempts() == [(attempt, "7", "wrong_key") for attempt in range(1, press + 1)], "Wrong-key rows did not match the presses."
        if press < 3:
            assert reply["expects"] == "key" and "Press 1" in reply["message"], "The menu did not repeat."
    assert reply["needs_human"] and call.saved()[:2] == ("needs_human", "held"), "Third wrong key did not hold the booking."
    call.open_case("normal")


def no_answer(client, case, logs):
    call = Call(client, case)
    first = call.send("no_answer")
    second = call.send("no_answer")
    assert call.attempts() == [(1, None, "no_answer"), (2, None, "no_answer")], "Two no-answer rows were not recorded."
    assert first["expects"] == "key" and second["needs_human"], "Expected one retry before handoff."
    assert call.saved()[:2] == ("needs_human", "held"), "Technician slot was not held."
    call.open_case("normal")


def changed_mind(client, case, logs):
    call = Call(client, case)
    call.send("key", "1")
    reply = call.send("text", "Actually, I will not be home")
    assert call.attempts() == [(1, "1", "confirmed")], "Original key press was not recorded."
    assert call.saved() == ("booked", "booked", "11-13"), "The old booking changed or was confirmed."
    assert reply["expects"] == "text" and "What day or time" in reply["message"], "No rescheduling question."
    assert logs.extractions.find_one({"thread_id": call.thread_id, "extracted.intent": "not_available"}), "Latest intent was not saved."
    decision = logs.decisions.find_one({"thread_id": call.thread_id, "action": "reschedule_requested"})
    assert decision, "Rescheduling decision was not recorded."
    case.reason = decision["reason"]


def vague_time(client, case, logs):
    call = Call(client, case)
    start = call.send("key", "3")
    assert start["expects"] == "text" and "What day or time" in start["message"], "Key 3 did not ask for the time first."
    sentence = "Come sometime after lunch, maybe"
    first = call.send("text", sentence)
    assert first["expects"] == "text" and "14-16 or 16-18" in first["message"], "Afternoon slots were not offered."
    second = call.send("text", sentence)
    extracted = list(logs.extractions.find({"thread_id": call.thread_id}))
    preferences = [(entry["extracted"]["slot_clarity"], entry["extracted"]["preferred_slot"]) for entry in extracted]
    case.database.append(f"Saved slot interpretations `{preferences}`.")
    assert preferences == [("vague", None), ("vague", None)], "A vague reply was guessed or not saved."
    assert second["needs_human"] and call.saved()[:2] == ("needs_human", "held"), "Second vague reply did not hand off."
    call.open_case("normal")


def full_slot(client, case, logs):
    call = Call(client, case)
    start = call.send("key", "3")
    assert start["expects"] == "text" and "What day or time" in start["message"], "Key 3 did not ask for the time first."
    before = next(row for row in postgres.get_schedule(tomorrow()) if row.visit_id == call.visit_id)
    full = call.send("text", "09-11 please")
    after = next(row for row in postgres.get_schedule(tomorrow()) if row.visit_id == call.visit_id)
    assert before == after and call.saved() == ("booked", "booked", "11-13"), "The original booking changed after a full choice."
    assert full["expects"] == "text" and "09-11 is full" in full["message"] and "14-16 or 16-18" in full["message"], "Free slots were not offered."
    problem = call.send("text", "14-16 works for me.")
    assert problem["expects"] == "text" and "What is the problem" in problem["message"], "The problem was not asked after the time."
    landmark = call.send("text", "The washing machine is not draining.")
    assert landmark["expects"] == "text" and "nearby landmark" in landmark["message"], "The landmark was not asked after the problem."
    assert call.saved() == ("booked", "booked", "11-13"), "The original booking changed before the details were collected."
    accepted = call.send("text", "My house is near the library.")
    assert accepted["done"] and accepted["outcome"] == "confirmed", "The free choice was not confirmed."
    assert call.saved() == ("confirmed", "confirmed", "14-16"), "The booking was not moved to the selected free slot."
    assert postgres.get_visit(call.visit_id).appliance == "Washing machine", "The booked appliance label changed."


def burning_smell(client, case, logs):
    call = Call(client, case)
    call.send("key", "1")
    reply = call.send("text", "Burning smell")
    assert reply["done"] and reply["needs_human"] and reply["expects"] is None, "Customer questioning continued despite danger."
    assert all(phrase in reply["message"] for phrase in ("Stop using", "Switch it off", "unplug it", "safe")), "Safety instructions were incomplete."
    assert call.saved()[:2] == ("needs_human", "held"), "Unsafe visit was not held."
    assert logs.extractions.count_documents({"thread_id": call.thread_id}) == 0, "The safety reply reached extraction."
    call.open_case("high")


def repair_cost(client, case, logs):
    call = Call(client, case)
    call.send("key", "1")
    actual_answer = rag.answer_question
    answers = []

    def observe(*args):
        result = actual_answer(*args)
        answers.append(result)
        return result

    with patch.object(rag, "answer_question", observe):
        reply = call.send("text", "How much will the repair cost?")
    assert len(answers) == 1 and not answers[0].answer_found and not answers[0].source, "RAG did not decline the unsupported price."
    assert reply["needs_human"] and reply["message"].startswith("I do not have that information"), "The safe price fallback was not returned."
    assert all(price not in reply["message"] for price in ("₹", "rupees", "150")), "The reply quoted a price."
    assert call.saved()[:2] == ("confirmed", "confirmed"), "The confirmed booking was lost during handoff."
    case.database.append("RAG returned `answer_found=False` and an empty source.")
    call.open_case("normal")


def do_not_call(client, case, logs):
    call = Call(client, case)
    call.send("key", "1")
    reply = call.send("text", "Do not call me again")
    assert reply["done"] and reply["needs_human"] and "Sorry" in reply["message"], "The opt-out was not acknowledged."
    assert call.saved()[:2] == ("needs_human", "held") and postgres.get_visit(call.visit_id).do_not_call, "Opt-out or held booking was not saved."
    call.open_case("normal")
    case.customer.append("(attempt to start a second call)")
    blocked = call._read(client.post("/calls", json={"visit_id": call.visit_id}), expected=409)
    assert "asked not to be called" in blocked["detail"], "The later call was not blocked by the opt-out."


_CASES = (
    ("Wrong key", wrong_key), ("No answer", no_answer), ("Changed mind", changed_mind), ("Vague time", vague_time),
    ("Full slot", full_slot), ("Burning smell", burning_smell), ("Repair cost", repair_cost), ("Do not call", do_not_call),
)


def _report(cases: list[Case], model: str, model_calls: int) -> None:
    timestamp = datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")
    lines = ["# Live call test results", "", f"- Run time: `{timestamp}`", f"- Model: `{model}`",
             f"- Command: `{_COMMAND}`", f"- Gemini request attempts: {model_calls}", "",
             "| Case | Scenario | Result |", "| --- | --- | --- |"]
    for case in cases:
        lines.append(f"| {case.number} | {case.title} | {'PASS' if case.passed else 'FAIL'} |")
    for case in cases:
        lines.extend(["", f"## {case.number}. {case.title} ({'PASS' if case.passed else 'FAIL'})", "",
                      "**Customer input**", "", *(f"- {item}" for item in case.customer), "",
                      "**Agent replies**", "", *(f"- {item.replace(chr(10), ' ')}" for item in case.replies), "",
                      "**Database result**", "", *(f"- {item}" for item in case.database), "",
                      f"**Reason** {case.reason}"])
    _REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    cases = [Case(number, title) for number, (title, _) in enumerate(_CASES, start=1)]
    budget = ModelBudget()
    with isolated_demo() as logs, ls.tracing_context(enabled=False), TestClient(app) as client:
        model = BoundedChat(budget)
        embeddings = BoundedEmbeddings(budget)
        with patch.object(llm, "get_chat_model", lambda: model), patch.object(rag, "get_chat_model", lambda: model), \
                patch.object(rag, "get_embeddings", lambda: embeddings), patch.object(rag, "_store", None):
            try:
                for case, (_, check) in zip(cases, _CASES, strict=True):
                    try:
                        reset(client)
                        check(client, case, logs)
                    except AssertionError as error:
                        case.reason = str(error) or "A case assertion failed."
                    except Exception as error:
                        case.reason = f"The case stopped with {type(error).__name__}."
                    else:
                        case.passed = True
                    print(f"{'PASS' if case.passed else 'FAIL'} {case.number}. {case.title} — {case.reason}", flush=True)
            finally:
                try:
                    reset(client)
                finally:
                    _report(cases, model.model, budget.used)
    print(f"{sum(case.passed for case in cases)}/{len(cases)} cases passed; {budget.used} Gemini request attempts.")
    print(f"Generated {_REPORT.relative_to(_REPORT.parents[1])}")
    return 0 if all(case.passed for case in cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
