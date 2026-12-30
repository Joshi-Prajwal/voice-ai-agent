# From call to schedule

The graph starts with a visit. It can pause for a keypad reply, a text reply, or a staff decision.

```mermaid
flowchart TD
    subgraph Calling["Calling agent"]
        Start["Load visit"] --> Menu["Play menu and listen for a key"]
        Menu --> Key["Record and handle the key"]
        Key -->|"Retry"| Menu
        Cancel["Cancel visit and release its slot"]
    end

    subgraph Detail["Detail agent"]
        Ask["Ask for details and listen"] --> Understand["Check safety and extract details"]
        Understand -->|"Need a clearer reply"| Ask
    end

    subgraph Retrieval["Service questions"]
        Rag["Retrieve FAQ or price-list chunks and check the answer"]
    end

    subgraph Decision["Decision agent"]
        Decide["Apply the booking rules"]
        Finish["Save the transcript and check the day"]
        Finish -.->|"All demo visits called and no booked rows remain"| Wait["Place eligible waiting customers tentatively"]
    end

    subgraph Human["Human handoff"]
        Ticket["Save the staff ticket"]
        Review["Pause for staff"]
        Apply["Keep, release, or move the booking"]
        Review --> Apply
        Apply -->|"Move could not be made"| Review
    end

    Key -->|"Key 1 or 3"| Ask
    Key -->|"Key 2"| Cancel
    Key -->|"Retry limit"| Ticket
    Understand -->|"Cancel"| Cancel
    Understand -->|"Service question"| Rag
    Understand -->|"Booking request"| Decide
    Understand -->|"Needs staff"| Ticket
    Rag -->|"Supported answer"| Ask
    Rag -->|"Unsupported"| Ticket
    Decide -->|"Need another choice"| Ask
    Decide -->|"Needs staff"| Ticket
    Decide -->|"Decision saved"| Finish
    Cancel --> Finish
    Ticket --> Finish
    Finish -->|"Handoff"| Review
    Finish -->|"Complete"| End(["End"])
    Apply -->|"Resolved"| Finish
```

The box for asking and listening groups separate nodes. Key 1 asks for the problem, landmark, then time. Key 3 asks for a new day or time before the problem and landmark. A full or vague time gets an immediate follow-up. After RAG answers a question, the graph goes directly back to `listen_text` and repeats the pending question.

| Node | What it does | File |
| --- | --- | --- |
| `start_call`, `play_menu`, `listen_key`, `handle_key` | Load the visit, play the menu, pause for a key, then save the attempt and select the next step. | [calling.py](../app/agents/calling.py) |
| `ask_details`, `listen_text`, `understand` | Ask what is missing, pause for a reply, check for safety and do-not-call phrases, then extract structured details when needed. | [detail.py](../app/agents/detail.py) |
| `answer_service_question` | Get a supported answer from retrieved service information or route to staff. | [detail.py](../app/agents/detail.py), [rag.py](../app/services/rag.py) |
| `decide` | Confirm or move a booking, ask for more information, or hand off. A full slot leaves the original booking in place. | [decision.py](../app/agents/decision.py) |
| `cancel_visit`, `create_ticket` | Cancel and release the slot, or save a human case and update the booking status. | [calling.py](../app/agents/calling.py) |
| `finish_call` | Save the transcript. When the day is ready, assign free slots from the waiting list and log the tentative placements. | [decision.py](../app/agents/decision.py), [postgres.py](../app/db/postgres.py) |
| `human_review`, `apply_human_decision` | Pause for staff, then apply their choice. Close the case after a successful resolution. | [calling.py](../app/agents/calling.py) |

## How a call pauses and continues

LangGraph pauses with `interrupt()`. Its PostgreSQL checkpointer saves the state under the call's thread ID. When the API receives a customer reply or staff decision, it checks the type of pause and resumes that same thread with the reply. A PostgreSQL lock lets only one request at a time change a visit, even when two different call threads refer to it. The graph wiring and route rules live in [build.py](../app/graph/build.py) and [routing.py](../app/graph/routing.py). The [API](../app/main.py) owns the checkpoint and resume calls.

The graph writes the MongoDB ticket in `create_ticket`, then saves the transcript in `finish_call` before pausing in `human_review`. The staff queue can show the ticket while the graph waits. LangGraph re-enters the paused node when it resumes, so ticket creation stays in its own step. If a staff member picks a full slot, the case stays open and the graph waits for another choice.
