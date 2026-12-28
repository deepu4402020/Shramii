# Booking platform integration

Proposed production design · One campaign per service date in Asia/Kolkata

```mermaid
flowchart LR
    B[Booking API] -->|Tomorrow's visits| W[Campaign worker]
    W -->|Consent check and dial| P[Call provider]
    P -->|Signed events| G[Webhook inbox]
    G -->|By visit ID| A[LangGraph]
    A -->|Reserve or release| B
    B -->|Transaction| S[(PostgreSQL)]
    S -->|Outbox| R[Relay]
    R --> M[(MongoDB)]
    R --> H[Human review queue]
    H -->|Resolve with version| B
```

**Read and dial.** Fetch `GET /visits?date=YYYY-MM-DD&status=booked`, `GET /availability` and `GET /standby`. Check consent and suppression immediately before `POST /calls`. Use an idempotency key per visit and attempt. Send only the contact and prompt required for that call.

**Receive.** Accept `POST /webhooks/calls` with provider event ID, call ID, sequence, visit ID, timestamp, event type and digit or transcript. Verify signature and timestamp. Insert into a unique event inbox before returning 202. Ignore duplicates and reconcile stale events against the current booking. Process opt-outs immediately across campaigns.

**Decide.** Use `PATCH /visits/{id}` with an expected version, reason and requested slot. The booking platform owns the transaction over customers, visits, technicians, schedule, waiting_list, call_responses and outbox. Lock the affected reservations and eligible standby row. Enforce unique (day, tech, slot). On 409, refresh availability and keep the original reservation pending review. Emit `visit.changed` after commit.

**Recover.** Retry timeouts and 5xx with exponential backoff and the same key, then dead-letter after three tries. Limit unanswered calls to one consent-checked retry. A worker replays outbox events into MongoDB calls by attempt ID and creates review tickets with `POST /cases`. Page a supervisor for urgent cases. Keep dispatch blocked until resolution. Alert on stale events or queue backlog. Redact identifiers from traces, encrypt transcripts, restrict reviewer access and expire recordings per retention policy.
