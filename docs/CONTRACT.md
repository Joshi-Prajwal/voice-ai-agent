# Contract

Shared function names, data shapes, and API bodies. Build exactly to this. Types live in `app/schemas.py`. 

## Shared types (`app/schemas.py`)

| Type | Shape | Example |
|---|---|---|
| `Slot` | `"09-11" \| "11-13" \| "14-16" \| "16-18"` | `"14-16"` |
| `VisitDetails` | detail-agent model output | `{"intent":"give_details","appliance":"fridge","problem":"not cooling","landmark":"near temple","preferred_date":null,"preferred_slot":"09-11","slot_clarity":"exact","is_urgent":false,"question":null,"language":"hi"}` |
| `RagAnswer` | `rag.answer_question()` return | `{"answer_found":true,"answer":"Visit charge is ₹150.","source":"price_list.md"}` |
| `CallState` | LangGraph state (TypedDict) | `{"visit_id":1,"customer_name":"Asha","menu_choice":"confirm","no_answer_count":0,"wrong_key_count":0,"vague_count":0,"transcript":[],"details":{},"offered_slots":[],"outcome":null,"handoff_reason":null,"decision_reason":null}` |

## Database and service functions

### `app/db/postgres.py`

| Function | Signature | Example |
|---|---|---|
| `get_visit` | `(visit_id: int) -> Visit` | `get_visit(1)` → `Visit(id=1, customer_name="Asha", appliance="fridge", status="booked", ...)` |
| `save_call_response` | `(visit_id: int, attempt: int, key_pressed: str \| None, outcome: CallOutcome) -> None` | `save_call_response(1, 1, "7", "wrong_key")` |
| `free_slots` | `(visit_date: date) -> list[str]` | `free_slots(date(2026,12,31))` → `["14-16", "16-18"]` |
| `move_visit` | `(visit_id: int, slot_id: str, reason: str) -> BookingResult` | `move_visit(1, "14-16", "Customer asked to move")` → `BookingResult(ok=True, slot_id="14-16")`; full slot → `BookingResult(ok=False, reason="slot full")` |
| `set_schedule_status` | `(visit_id: int, status: ScheduleStatus, reason: str) -> None` | `set_schedule_status(1, "confirmed", "Confirmed by customer")` |
| `update_visit` | `(visit_id: int, **fields) -> None` | `update_visit(1, problem="not cooling", landmark="near temple")` |
| `set_do_not_call` | `(customer_id: int) -> None` | `set_do_not_call(5)` |
| `fill_waitlist` | `(visit_date: date) -> list[Placement]` — safe to run twice | `fill_waitlist(date(2026,12,31))` → `[Placement(customer_id=9, customer_name="Meena", visit_id=11, slot_id="11-13")]` |
| `get_schedule` | `(visit_date: date) -> list[ScheduleRow]` | `get_schedule(date(2026,12,31))` → `[ScheduleRow(visit_id=1, technician_id=1, technician="Ravi", slot_id="09-11", customer="Asha", appliance="fridge", status="confirmed", reason=None)]` |
| `get_waiting_list` | `() -> list[WaitingCustomer]`: customers still waiting, longest first | `[WaitingCustomer(customer_id=11, customer_name="Riya Bose", appliance="Refrigerator", preferred_slot="09-11")]` |

### `app/db/mongo.py`

| Function | Signature | Example |
|---|---|---|
| `save_transcript` | `(thread_id: str, visit_id: int, turns: list[dict]) -> None` | `save_transcript("t1", 1, [{"speaker":"agent","text":"Press 1...","time":"2026-12-30T10:00:00"}])` |
| `save_extraction` | `(thread_id: str, raw_text: str, extracted: dict, model: str) -> None` | `save_extraction("t1", "fridge not cooling", {"appliance":"fridge",...}, "gemini-flash-lite")` |
| `save_decision` | `(thread_id: str, visit_id: int, agent: str, action: str, reason: str, sent_to_human: bool, priority: str) -> None` | `save_decision("t1", 1, "decision", "keep_slot", "Confirmed by customer; original slot kept.", False, "normal")` |
| `open_human_cases` | `() -> list[HumanCase]` | `open_human_cases()` → `[HumanCase(thread_id="t3", visit_id=3, priority="high", human_status="open", ...)]` |
| `close_human_case` | `(thread_id: str) -> None` | `close_human_case("t3")` |

### `app/services/rag.py` (the model comes from `app/services/llm.py`)

| Function | Signature | Example |
|---|---|---|
| `answer_question` | `(question: str, language: str) -> RagAnswer` | `answer_question("How much will the repair cost?", "en")` → `RagAnswer(answer_found=False, answer="I do not have that information...", source="")` |

### `app/db/seed.py`

| Function | Signature | Example |
|---|---|---|
| `reset_demo_data` | `() -> None`: clears and reloads the mock data in both databases, and removes saved calls | `reset_demo_data()` |

## Model functions

### `app/services/llm.py`

| Function | Signature | Example |
|---|---|---|
| `get_chat_model` | `() -> BaseChatModel` | `get_chat_model().with_structured_output(RagAnswer)` |
| `get_embeddings` | `() -> Embeddings` | `InMemoryVectorStore(get_embeddings())` |

Tests use a small fake model.

## API (FastAPI, `app/main.py`)

| Method and path | Request body | Reply body | Example |
|---|---|---|---|
| `POST /calls` | `StartCallRequest {visit_id}` | `StartCallReply {thread_id, message, expects}` | `{"visit_id":1}` → `{"thread_id":"t1","message":"Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.","expects":"key"}` |
| `POST /calls/{thread_id}/input` | `CallInputRequest {type, value}` | `CallInputReply {message, done, needs_human, expects, outcome, reason}` | `{"type":"key","value":"1"}` → `{"message":"Thanks, a few quick questions. What is the problem?","done":false,"needs_human":false,"expects":"text","outcome":null,"reason":null}` |
| `GET /visits` | — | `list[Visit]` | `[{"id":1,"customer_name":"Asha","status":"booked",...}]` |
| `GET /schedule` | — | `list[ScheduleRow]` | `[{"visit_id":1,"technician_id":1,"technician":"Ravi","slot_id":"09-11","customer":"Asha","appliance":"fridge","status":"confirmed","reason":null}]` |
| `GET /waiting-list` | — | `list[WaitingCustomer]` | `[{"customer_id":11,"customer_name":"Riya Bose","appliance":"Refrigerator","preferred_slot":"09-11"}]` |
| `GET /human-cases` | — | `list[HumanCase]` | `[{"thread_id":"t3","visit_id":3,"customer_name":"Meena","priority":"high","reason":"Burning smell reported",...}]` |
| `POST /human-cases/{thread_id}/resolve` | `HumanResolveRequest {action, slot_id}` | `{"ok": true}` | `{"action":"move","slot_id":"14-16"}` → `{"ok":true}` |
| `POST /day/close` | — | `{"placed": list[Placement]}` | `{}` → `{"placed":[{"customer_id":9,"customer_name":"Meena","visit_id":11,"slot_id":"11-13"}]}` |
| `POST /demo/reset` | — | `{"ok": true}` | dev only, reloads mock data |

## Errors

Every error reply is `{"detail": "a sentence the user can read"}`. The screen shows `detail`. It shows "Could not reach the server" only when there is no reply.

## Screen rules

- `expects` tells the screen what to show: keypad for `key`, text box and mic for `text`, nothing when it is `null`.
- When `done` is true, `outcome` and `reason` give the final result. The screen then loads `GET /schedule` and `GET /human-cases` again.
- `GET /schedule` returns only booked places. The screen always draws all 3 technicians and 4 slots, and shows missing places as free.
- `customer_name` in a human case is added by the API from PostgreSQL.

## Merge rule for `details`

A new non-null `VisitDetails` field replaces the old value in `CallState["details"]`. A null field never deletes a known value. `slot_clarity="exact"` requires `preferred_slot`; `vague`/`missing` have `preferred_slot=null`.
