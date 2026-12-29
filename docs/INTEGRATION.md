# Booking-platform integration

Today the demo runs a local call graph and staff queue with PostgreSQL and MongoDB. The external platform, job queue, telephony, support desk and delivery tables are proposed.

```mermaid
---
config:
  themeVariables:
    fontFamily: Arial
    fontSize: 20px
  flowchart:
    nodeSpacing: 22
    rankSpacing: 24
    padding: 8
---
flowchart LR
    Platform["Booking platform"] -->|"Visit events"| API["Our API"]
    API --> Queue["Job queue"]
    Queue --> Agent["Voice agent"]
    Agent -->|"Updates and events"| Platform
    Agent -->|"Places call"| Phone["Telephony"]
    Phone -->|"Status and keys"| API
    Agent --> DB[("PostgreSQL / MongoDB")]
    Agent --> Desk["Support desk"]
    Queue -.->|"5 failures"| Dead["Dead-letter queue + alert"]
```

## API calls and events

| Direction | Call or event and purpose |
| --- | --- |
| We call the platform | **GET /visits?date=** loads a day's visits. **GET /technicians/availability** checks free slots. **PATCH /visits/{id}** updates the booking using its current version. |
| Platform sends us | **visit.created** queues a new visit. **visit.updated** refreshes its details. **visit.cancelled** cancels any pending call work. |
| Telephony sends us | **Call status** reports progress or a dropped call. **Keypad events** deliver the customer's menu choice. |
| We send out | **visit.confirmed** reports an agreed booking. **visit.released** reports a freed slot. **case.needs_human** asks the support desk to follow up. |

## Records

Platform customers and visits map to PostgreSQL `customers` and `visits`. Technician availability maps to `technicians`, `slots` and `schedule`. MongoDB keeps call transcripts, extractions and decisions. Add `external_refs` to map external IDs to local records, `webhook_events` to record unique delivery IDs, and `outbox` to hold changes and events awaiting delivery.

## Failure handling

| Failure | Response |
| --- | --- |
| Duplicate webhook | Store the unique event ID and ignore repeat deliveries. |
| Platform down | Keep updates in the outbox and retry with increasing delays. Optionally alert from a dead-letter queue after five failures. |
| Model down | Retry twice, then open a case for staff. |
| Call dropped | Call back and reattach the new call to the saved conversation checkpoint. |
| Both systems change a slot | The booking platform owns the booking. On a version conflict, reload the latest record and decide again. |
| Fake webhook | Verify the sender's signature before accepting or queuing events. |
