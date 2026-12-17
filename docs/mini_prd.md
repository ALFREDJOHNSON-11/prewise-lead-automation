# Mini Product Requirements Document: Prewise Lead Automation

## 1. Problem

Technology-services enquiries can arrive through different channels and in inconsistent formats. Manually reviewing, qualifying, prioritizing, and following up on every enquiry is time-consuming and can lead to missed or inconsistently handled prospects.

## 2. Product objective

Build a prototype that captures Instagram-style and website-style leads, normalizes their data, extracts relevant facts, calculates an explainable lead score, and recommends a safe next action.

## 3. Users

- **Sales/operations owner:** reviews prioritized leads and follows up with prospects.
- **Human reviewer:** handles sensitive, adversarial, incomplete, or uncertain enquiries.
- **Administrator/developer:** monitors system behaviour, evaluation results, and audit records.

## 4. Functional requirements

| ID | Requirement | Implementation |
|---|---|---|
| FR-01 | Accept two channel-shaped payloads | Instagram and website API endpoints |
| FR-02 | Normalize lead fields | Shared Pydantic lead model |
| FR-03 | Extract need, budget, timeline, authority, company, location | Gemini structured qualification |
| FR-04 | Validate model output | Pydantic schema and evidence checks |
| FR-05 | Score leads consistently | Deterministic Python rubric |
| FR-06 | Route by score and safety state | Hot/Warm/Cold/human-review policy |
| FR-07 | Persist lead and activity history | SQLite CRM |
| FR-08 | Avoid duplicate records/actions | Deduplication and idempotency keys |
| FR-09 | Respect opt-out and terminal statuses | Routing and status-transition guards |
| FR-10 | Evaluate behaviour | 30-case synthetic evaluation harness |

## 5. Non-functional requirements

- **Reliability:** malformed model output and API failures must fail safely.
- **Security:** inbound text is untrusted; prompt injection must not override policy.
- **Privacy:** use synthetic test data; do not commit credentials.
- **Explainability:** score reasons and routing decisions should be recorded.
- **Auditability:** persist relevant lead activity and action history.
- **Latency:** measure mean, median, and P95; avoid claiming a guaranteed response time.
- **Idempotency:** webhook retries must not create repeated records or actions.

## 6. Routing policy

- Hot: generate a consultation invitation (simulated; not a confirmed booking).
- Warm: generate a personalized follow-up (simulated).
- Cold: nurture or park without an immediate message.
- Sensitive, prompt-injection, or genuinely unclear cases: human review.
- Opted-out: block automated outreach.

## 7. Out of scope

- Live Instagram or website production integrations.
- Sending real emails, DMs, or SMS.
- Calendar availability checks or confirmed appointment booking.
- Production deployment, authentication, and multi-tenant CRM integration.
- Use of real customer data in the evaluation dataset.

## 8. Success measures

The prototype is evaluated on score accuracy, Hot-lead recall, field extraction accuracy, routing correctness, duplicate handling, webhook idempotency, API failures, and latency. The recorded synthetic evaluation results are documented in `evaluation/results/report.md`.

## 9. Assumptions and risks

- The 30 synthetic examples are representative only for basic prototype testing.
- Human-authored gold labels may contain ambiguity.
- Model responses and latency may vary between runs.
- Cost is not reported unless verified usage/pricing data is available.
- Production use requires human review design, channel integrations, privacy controls, monitoring, and further testing.
