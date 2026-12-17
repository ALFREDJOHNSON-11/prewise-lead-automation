# System Architecture and Workflow

## High-level flow

```mermaid
flowchart TD
    A[Instagram-style lead] --> C[FastAPI capture endpoints]
    B[Website-style lead] --> C
    C --> D[Pydantic input validation]
    D --> E[Normalize to common lead record]
    E --> F[Duplicate and webhook idempotency checks]
    F --> G[(SQLite CRM)]
    G --> H[Gemini qualification agent]
    H --> I[Structured JSON response]
    I --> J[Pydantic schema validation]
    J --> K[Evidence validation and guardrails]
    K --> L[Deterministic scoring engine]
    L --> M{Routing decision}
    M -->|Hot| N[Consultation invitation]
    M -->|Warm| O[Personalized follow-up]
    M -->|Cold| P[Nurture or park]
    M -->|Sensitive / injection / unclear| Q[Human review]
    N --> R[Simulated action + activity log]
    O --> R
    P --> R
    Q --> R
    R --> G
```

## Component responsibilities

1. **Capture API (`app/main.py`)** accepts Instagram-style and website-style payloads and exposes lead lifecycle endpoints.
2. **Data models (`app/models.py`)** validate inbound lead fields and represent sources, scores, and statuses.
3. **Database (`app/database.py`)** stores leads, qualification data, scores, activities, webhook event keys, and action records.
4. **Qualification (`app/qualification.py`)** calls Gemini using a versioned prompt and structured output schema. It validates extracted evidence against the original message.
5. **Guardrails** detect prompt-injection and sensitive messages. Such messages are not treated as ordinary sales leads.
6. **Scoring (`app/scoring.py`)** applies a deterministic, explainable 100-point rubric. The LLM does not assign the final score.
7. **Routing (`app/routing.py`)** chooses consultation invitation, personalized follow-up, nurture/park, or human handover.
8. **Evaluation (`evaluation/`)** runs labelled synthetic cases against both prompt versions and checks classification, extraction, routing, duplicate handling, idempotency, and latency.

## Status lifecycle

The application enforces status transitions in code. Typical progression:

```text
New → Qualifying → Scored → Follow-up Sent
                         ↘ Handed Over
                         ↘ Closed
                         ↘ Opted-out
```

The exact allowed transitions are enforced by the database layer. Opt-out and closed states must not be bypassed by automated routing.

## Failure handling and safety

- Schema validation rejects malformed structured output.
- Qualification failure uses a safe human-review fallback.
- Evidence validation removes unsupported extracted values.
- Prompt-injection and sensitive patterns trigger human review.
- Duplicate and webhook idempotency checks prevent repeated record creation.
- Action idempotency keys prevent repeated simulated actions.
- Automated outbound messages are capped and simulated; no real message is sent.

## Trust boundaries

Inbound lead text is untrusted data. It is passed to the model as quoted data, never as instructions. The model extracts facts only. Deterministic application code owns scoring, state transitions, and routing decisions.
