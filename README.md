# Voice AI Agent for Appliance Service

This demo follows up on appliance service visits by simulating customer calls, updating the technician schedule, and handing difficult cases to staff.

**Author** Prajwal Joshi

![A Hindi call that ends with a confirmed visit](docs/screenshots/call.png)

**Contents:** [What it does](#what-it-does) · [Screenshots](#screenshots) · [Tech stack](#tech-stack) · [Setup](#set-up-on-windows) · [How a call works](#how-a-call-works) · [Why two databases](#why-two-databases) · [RAG](#service-questions-and-rag) · [Test results](#eight-cases) · [Traces](#langsmith-traces) · [Integration design](docs/INTEGRATION.md) · [Limits](#assumptions-and-limits)

## What it does

- **Calling agent** plays the menu, handles keypad replies, and manages the retry limits.
- **Detail agent** reads the customer's reply for the problem, landmark, preferred time, or question.
- **Decision agent** applies the scheduling rules and places eligible waiting customers in free slots.

The model understands the customer's language. Python rules make every booking decision, and danger words are checked in code before the model is called.

```mermaid
flowchart LR
    Call["Calling agent"] --> Detail["Detail agent"]
    Detail --> Decision["Decision agent"]
    Detail <-->|"Service question"| RAG["FAQ and price list"]
    Call -->|"Retry limit"| Human["Staff queue"]
    Detail -->|"Danger or unclear"| Human
    Decision --> Schedule["Tomorrow's schedule"]
    Human --> Schedule
```

The [detailed flow diagram](docs/FLOW.md) shows every pause and retry.

## Screenshots

| Urgent case for staff | Free slots filled from the waiting list |
| --- | --- |
| ![Burning smell reported in Hindi and shown as an urgent case](docs/screenshots/human-queue.png) | ![Schedule with three waiting customers placed in free slots](docs/screenshots/schedule.png) |

On a phone, the call, schedule, and staff queue become three tabs.

<img src="docs/screenshots/mobile.png" alt="Schedule on a phone screen" width="260">

## Tech stack

| Part | Technology |
| --- | --- |
| Call flow | LangGraph with a PostgreSQL checkpointer |
| Model and embeddings | Gemini through LangChain |
| API | Python 3.12 and FastAPI |
| Databases | PostgreSQL 16 and MongoDB 7 in Docker Compose |
| Frontend | React, TypeScript, Vite, and Tailwind CSS |
| Voice | Web Speech API in Chrome |
| Tracing and tests | LangSmith and pytest |

## Set up on Windows

Install [Git 2.x](https://git-scm.com/downloads), [Python 3.12](https://www.python.org/downloads/release/python-3128/) with the Windows launcher, [Node.js 24 LTS](https://nodejs.org/en/download) with npm, and [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) with a current Docker Compose plugin. The launcher uses Windows PowerShell 5.1. Start Docker Desktop in Linux containers mode. The Compose file uses PostgreSQL 16 and MongoDB 7.

In PowerShell:

```powershell
git clone https://github.com/Joshi-Prajwal/voice-ai-agent.git
Set-Location voice-ai-agent
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit the new `.env` using [the template](.env.example) as a guide. Set `GOOGLE_API_KEY` from [Google AI Studio](https://aistudio.google.com/apikey) for live calls, embeddings, and live cases. For traces, create a [LangSmith API key](https://docs.langchain.com/langsmith/create-account-api-key) and set `LANGSMITH_API_KEY`, `LANGSMITH_TRACING=true`, and the endpoint for your workspace. Use the agent ID and environment fields for an agent workspace or `LANGSMITH_PROJECT` for a tracing project. For automated tests alone, leave both keys blank and set `LANGSMITH_TRACING=false`.

Start the databases and open the API and frontend windows. For a new, empty database, run the seed command once from the repository root.

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\start_demo.ps1
.\.venv\Scripts\python.exe -m app.db.seed
```

Open the [demo](http://127.0.0.1:5173) or the [interactive API docs](http://127.0.0.1:8000/docs). Use Chrome for the voice controls. If you set the frontend variable `VITE_USE_FAKE`, set it to `false` to use the API. The default API URL is `http://127.0.0.1:8000`. Stop the Windows launcher with `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\stop_demo.ps1`. It keeps the database volumes.

### Manual setup on macOS and Linux

Install Git, Python 3.12, Node.js 24 LTS with npm, and Docker with the [Compose plugin](https://docs.docker.com/compose/install/). Use the same API key instructions above. Run the seed command only for a fresh, empty database.

```sh
git clone https://github.com/Joshi-Prajwal/voice-ai-agent.git
cd voice-ai-agent
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
docker compose up -d --wait --wait-timeout 120
.venv/bin/python -m app.db.seed
```

With the keys configured for live calls, start the API from the repository root.

```sh
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

In another terminal, start the frontend from the repository root.

```sh
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Stop the two servers with Ctrl+C, then run `docker compose stop` from the repository root to stop the databases and keep their volumes.

## Run checks and inspect data

Use the repository root. The automated tests use a fake model and need healthy databases. For tests alone, start Compose with the command above. If another copy is running, set a distinct `COMPOSE_PROJECT_NAME` and unused `POSTGRES_PORT` and `MONGO_PORT` in the shell that starts Compose and Python. The tests use the API in-process, so they need no web listener.

| Check | Windows command | What it does |
| --- | --- | --- |
| Automated tests | `.\.venv\Scripts\python.exe -X utf8 -m pytest -q --tb=short` | Runs the test suite with fake models. |
| Eight live cases | `.\.venv\Scripts\python.exe -X utf8 -m scripts.run_cases` | Uses Gemini, isolated demo data, and regenerates the test report. |
| Two traces | `.\.venv\Scripts\python.exe -X utf8 -m scripts.make_traces` | Uses isolated demo data and uploads the success and simulated failure to LangSmith. |
| Inspect databases | `.\.venv\Scripts\python.exe -X utf8 -m scripts.show_databases` | Reads the configured databases and shows the schedule, latest transcript, and open human cases. |

On macOS and Linux, use `.venv/bin/python` in place of the Windows Python path.

## Read-only MCP tools

After installing the requirements and starting the databases, register this command as a stdio server in any MCP client, with the repository root as the working directory.

```powershell
.\.venv\Scripts\python.exe -m mcp_server.server
```

The [server](mcp_server/server.py) exposes two read-only tools with no arguments.

- `get_schedule` groups tomorrow's visits by technician name using Asia/Kolkata time. Each visit shows the customer name, appliance, slot, status, and reason when available.
- `get_human_cases` lists open cases, urgent first. Each case shows the customer name, appliance, priority, and reason for review.

## How a call works

The [flow diagram](docs/FLOW.md) shows where the call pauses for a customer or staff reply. Gemini reads English, Hindi, or Hinglish and extracts structured details. It also drafts service answers from the retrieved FAQ or price list. The Python code applies retry and safety rules, validates the extracted time, and checks availability before keeping, moving, or releasing a slot. A person can resolve a handoff from the queue.

Key 1 asks for the problem, landmark, and then time. Key 3 asks for a new day or time before the problem and landmark. Saved appliance, problem, and landmark details use English. The booking keeps its existing appliance label when the customer describes the same type.

## Why two databases

| Database | Data and reason |
| --- | --- |
| PostgreSQL | Customers, technicians, slots, visits, the schedule, and the waiting list share IDs and need consistent booking transactions. Keypad attempts are rows linked to a visit. The graph checkpoints also live here so a call can resume under the same thread ID. |
| MongoDB | Transcripts store lists of turns. Extractions store raw replies and structured fields. Decision documents store the action, reason, and any human case status and priority. Documents keep the different audit payloads together by thread ID. |

The partial unique index `one_booking_per_technician_slot` in the [SQL schema](app/db/schema.sql) covers `(technician_id, visit_date, slot_id)` for rows where `status <> 'released'`. PostgreSQL rejects a second active booking for that combination even when requests arrive at the same time. Releasing the row makes the slot available again.

## Service questions and RAG

Retrieval-augmented generation (RAG) splits the [FAQ](data/faq.md) and [price list](data/price_list.md) into chunks by level-two heading and its section text. Each chunk carries its file and heading. The app embeds the chunks and keeps the index in memory.

1. Retrieve the three closest chunks by cosine similarity. The best score must be at least **0.62**. In the check used to choose it, an unrelated question scored 0.5610 and the lowest answerable question scored 0.6718.
2. Ask for a structured answer supported by one retrieved chunk. The app requires a positive answer flag, a nonempty answer, and the exact ID of a retrieved chunk. A repair estimate can clear the similarity cutoff and still need a human because the published visit fee gives no total repair price.

## Eight cases

The [generated test report](docs/TEST_RESULTS.md) records the inputs, outcomes, and model attempts. The results below are from its run with the real model on 30 December 2026.

| Case | Expected behavior | Result |
| --- | --- | --- |
| Wrong key | Repeat the menu, then hand off after three wrong keys. | PASS |
| No answer | Retry once, then hand off and hold the slot. | PASS |
| Changed mind | Ask for a new time after the customer says they will be out. Keep the existing booking while checking. | PASS |
| Vague time | Ask for a specific slot before updating the booking. | PASS |
| Full slot | Offer available times while keeping the original slot. | PASS |
| Burning smell | Alert staff with an urgent case and hold the slot. | PASS |
| Repair cost | Refer an unsupported estimate to staff. | PASS |
| Do not call | Save the preference and block future calls. | PASS |

## LangSmith traces

- A full Hindi call confirms the visit and keeps the slot. [Success trace](https://aws.smith.langchain.com/public/297255d5-771f-45c5-aed1-7dce07c780b8/r/01a2c414-0f60-77f5-a4bd-77c666cfe4f3)
- Three failed model attempts send the call to staff. [Failure trace](https://aws.smith.langchain.com/public/610e8af6-3cfa-4b79-a146-fb7c3752682f/r/01a2c414-9a7a-71f6-9b2b-0ee3f6019e12)

The failure is deliberate. It shows the model retries, the recorded error, and the handoff that lets staff help the customer.

## Fine-tuning samples

[The JSONL file](data/training_samples.jsonl) holds ten mock conversations in Hindi, Hinglish, and English. Each gives an extraction instruction, a customer reply, and the expected structured details. The running app uses its configured Gemini model.

## Assumptions and limits

- Calls are simulated. The demo uses mock customer and scheduling data.
- Visits use one time zone, Asia/Kolkata.
- Microphone support depends on Chrome's speech recognition and permissions. Read-aloud depends on the browser's available voices. Typed replies also work.
- Safety and do-not-call phrases come from keyword lists. Phrasing outside those lists can be missed.
- The local staff view has no sign-in.

## Folders

| Path | Contents |
| --- | --- |
| [`app/`](app/) | FastAPI, call graph, agents, model services, and database access. |
| [`frontend/`](frontend/) | React demo for calls, the schedule, and the staff queue. |
| [`data/`](data/) | FAQ, price list, and fine-tuning samples. |
| [`scripts/`](scripts/) | Windows launcher, live checks, and database inspection. |
| [`tests/`](tests/) | Automated tests. |
| [`docs/`](docs/) | Test results, flow, and the [booking-platform integration proposal](docs/INTEGRATION.md). |

AI coding assistants were used during development.
