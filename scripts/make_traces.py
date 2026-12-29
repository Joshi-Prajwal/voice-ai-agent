"""Upload two grouped LangSmith traces of the mock Hindi call."""

import json
import logging
import os
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import langsmith as ls
import requests
from fastapi.testclient import TestClient

from app.db import postgres
from app.main import app
from scripts.demo import isolated_demo, reset


_SUCCESS = "voice_call_success"
_FAILURE = "voice_call_model_failure"
_PARENT_ERROR = "Simulated model failure: the model failed 3 times, and the call was handed to a person."
_REPLIES = ("मेरे फ्रिज में ठंडक नहीं हो रही है।", "मेरा घर शिव मंदिर के पास है।", "हाँ, 09-11 का समय ठीक है।")
_MOCK_PHONE = re.compile(r"\+9100000000\d{2}")


class Uploads:
    """Check write acknowledgements without printing request data or credentials."""

    def __init__(self):
        self.runs = {}
        self.rejected = []

    def observe(self, response, *args, **kwargs):
        path = urlsplit(response.request.url).path
        if response.request.method not in ("POST", "PATCH") or "/runs" not in path:
            return response
        body = response.request.body
        if not body:
            return response
        if isinstance(body, bytes):
            body = body.decode("utf-8")
        payload = json.loads(body)
        if _MOCK_PHONE.search(body):
            self.rejected.append("unexpected customer phone in trace payload")
        run_id = payload.get("id") or path.rsplit("/", 1)[-1]
        if 200 <= response.status_code < 300:
            self.runs.setdefault(run_id, {}).update(payload)
        else:
            self.rejected.append(f"HTTP {response.status_code}")
        return response


def _body(response) -> dict:
    if response.status_code != 200:
        raise RuntimeError(f"Call request returned HTTP {response.status_code}.")
    return response.json()


def trace_call(api: TestClient, name: str, *, failure: bool):
    os.environ["SIMULATE_LLM_FAILURE"] = "true" if failure else "false"
    reset(api)
    with ls.trace(name, "chain", inputs={"visit_id": 1, "language": "hi"}, metadata={"visit_id": 1}) as root:
        started = _body(api.post("/calls", json={"visit_id": 1}))
        thread_id = started["thread_id"]
        root.add_metadata({"thread_id": thread_id})
        endpoint = f"/calls/{thread_id}/input"
        result = _body(api.post(endpoint, json={"type": "key", "value": "1"}))
        for reply in _REPLIES:
            assert result["expects"] == "text", "The Hindi call stopped before all details were asked."
            result = _body(api.post(endpoint, json={"type": "text", "value": reply}))
            if failure:
                break
        expected = "needs_human" if failure else "confirmed"
        assert result["done"] and result["outcome"] == expected, "The call did not reach its expected outcome."
        assert postgres.get_visit(1).status == expected, "The expected visit status was not saved."
        if failure:
            assert result["reason"] == "Automatic understanding is not available.", "The handoff reason was different."
        root.end(outputs=result, error=_PARENT_ERROR if failure else None)
    return root, thread_id


def _verify_uploaded(uploads: Uploads, root, thread_id: str, *, failure: bool) -> int:
    root_id = str(root.id)
    accepted = uploads.runs.get(root_id, {})
    assert accepted.get("end_time"), "LangSmith did not acknowledge the completed parent trace."
    assert accepted.get("error") == (_PARENT_ERROR if failure else None), "The parent error did not match the call outcome."
    outputs = accepted.get("outputs", {})
    assert outputs.get("outcome") == ("needs_human" if failure else "confirmed"), "The parent is missing the call outputs."
    assert outputs.get("done") and outputs.get("needs_human") is failure, "The parent call outputs are incomplete."
    graph_runs = [run for run in uploads.runs.values() if run.get("trace_id") == root_id and
                  run.get("name", "").startswith("voice_call_") and run.get("parent_run_id") == root_id]
    assert len(graph_runs) == (3 if failure else 5), "The API turns were not grouped under their parent trace."
    assert all(run.get("extra", {}).get("metadata", {}).get("thread_id") == thread_id for run in graph_runs), (
        "A call step did not carry its conversation metadata."
    )
    errors = [run for run in uploads.runs.values() if run.get("trace_id") == root_id and run.get("run_type") == "llm"
              and "SIMULATE_LLM_FAILURE" in (run.get("error") or "")]
    assert len(errors) == (3 if failure else 0), "The trace did not contain the expected Gemini error attempts."
    return len(graph_runs)


def main() -> int:
    logging.getLogger("langsmith").setLevel(logging.CRITICAL)
    uploads = Uploads()
    try:
        with isolated_demo(), requests.Session() as session, TestClient(app) as api:
            session.hooks["response"].append(uploads.observe)
            tracing = ls.Client(session=session, auto_batch_tracing=False, timeout_ms=10000)
            with ls.tracing_context(enabled=True, client=tracing):
                try:
                    traces = [trace_call(api, _SUCCESS, failure=False), trace_call(api, _FAILURE, failure=True)]
                finally:
                    try:
                        reset(api)
                    finally:
                        tracing.flush(timeout=30)
            assert not uploads.rejected, f"LangSmith write failure: {', '.join(uploads.rejected)}."
            for (root, thread_id), failure in zip(traces, (False, True), strict=True):
                turns = _verify_uploaded(uploads, root, thread_id, failure=failure)
                time = root.start_time.astimezone(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")
                result = "needs_human; 3 model errors" if failure else "confirmed"
                print(f"{root.name} | {time} | {turns} API turns | {result} | LangSmith accepted | run {root.id}")
                if failure:
                    print(f"Parent error: {uploads.runs[str(root.id)]['error']}")
    except AssertionError as error:
        print(f"Trace verification failed: {error}")
        return 1
    except Exception as error:
        print(f"Trace creation stopped ({type(error).__name__}).")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
