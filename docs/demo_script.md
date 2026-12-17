# 3–5 Minute Demo Script

## Before recording

1. Activate the project virtual environment.
2. Confirm `.env` contains a valid Gemini API key and is excluded from Git.
3. Start the API: `uvicorn app.main:app --reload`.
4. Open `http://127.0.0.1:8000/docs`.
5. Use synthetic example data only. Do not show the `.env` file or API key.

## Suggested narration and actions (approximately 4 minutes)

### 0:00–0:30 — Introduction
“Prewise Lead Automation is a prototype that captures leads from two channel-shaped sources, qualifies them with structured AI extraction, scores them deterministically, and routes them to a simulated next action.”

### 0:30–1:10 — Capture
Show `/docs`. Demonstrate the Instagram-style and website-style capture endpoints using synthetic lead payloads. Explain that both are normalized into a shared lead record.

### 1:10–2:00 — Qualify and score
Show a lead record. Run qualification and scoring. Explain that Gemini extracts facts, while Python applies the scoring rubric. Point out the evidence checks and the reason behind the score.

### 2:00–2:50 — Route and safety
Demonstrate the action endpoint for a synthetic lead. Explain Hot consultation invitation, Warm follow-up, Cold park, and human review for sensitive, adversarial, or unclear cases. Emphasize that messages are simulated and no appointment is actually booked.

### 2:50–3:40 — CRM and idempotency
Show the lead detail, activities, and actions endpoints. Explain duplicate prevention, webhook idempotency, action idempotency, and opt-out protection.

### 3:40–4:30 — Evaluation
Show `evaluation/results/report.md`. Summarize the 30 synthetic cases, v1/v2 prompt comparison, classification, routing, extraction, duplicate/idempotency metrics, and latency. Disclose the small synthetic dataset and P95 latency.

### 4:30–4:45 — Close
“This prototype demonstrates a traceable and safety-aware lead workflow. Live channel integrations and real outbound messaging are intentionally outside the assignment scope.”
