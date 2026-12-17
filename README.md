# Prewise Lead Automation

An AI-assisted lead automation prototype for technology-services enquiries. It implements a simulated **Capture → Qualify → Score → Route → Act** workflow using FastAPI, Gemini structured extraction, deterministic Python scoring, and SQLite CRM storage.

> **Safety and scope:** This is an assignment prototype using synthetic evaluation data. Outbound messages are generated and logged in simulation mode; they are not sent to real people. No real Instagram integration is included.

## Features

- Accepts Instagram-style and website-style lead payloads through separate API endpoints.
- Normalizes incoming records into a common lead schema.
- Uses Gemini structured output and Pydantic validation to extract need, budget, timeline, decision authority, company, and location.
- Checks extracted values against message evidence to reduce unsupported facts.
- Uses deterministic, explainable scoring rather than asking the LLM to assign Hot/Warm/Cold.
- Routes Hot, Warm, Cold, ambiguous, sensitive, and prompt-injection cases according to explicit rules.
- Stores leads, status changes, activities, webhook events, and simulated actions in SQLite.
- Includes opt-out protection, duplicate detection, idempotency, and an evaluation harness with 30 synthetic cases.
- Compares two versioned qualification prompts.

## Architecture

```mermaid
flowchart TD
    A[Instagram-style payload] --> C[Capture API]
    B[Website-style payload] --> C
    C --> D[Normalize and validate]
    D --> E[Deduplicate and check idempotency]
    E --> F[SQLite CRM]
    F --> G[Gemini structured qualification]
    G --> H[Evidence and safety validation]
    H --> I[Deterministic scoring]
    I --> J{Routing policy}
    J -->|Hot| K[Consultation invitation]
    J -->|Warm| L[Personalized follow-up]
    J -->|Cold| M[Nurture or park]
    J -->|Sensitive, injection, unclear| N[Human review]
    K --> O[Simulated action and audit log]
    L --> O
    M --> O
    N --> O
    O --> F
```

See [`docs/architecture.md`](docs/architecture.md) for workflow details.

## Technology

- Python 3.13
- FastAPI and Uvicorn
- Pydantic
- Google Gen AI SDK (Gemini)
- SQLite
- pytest
- scikit-learn (evaluation metrics)

## Setup

### 1. Clone the repository

```bash
git clone <git clone https://github.com/ALFREDJOHNSON-11/prewise-lead-automation.git>
cd prewise-lead-automation
```

### 2. Create and activate a virtual environment

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure the API key

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_google_ai_studio_api_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Never commit `.env` or expose the API key in screenshots, logs, or the repository. The supplied `.gitignore` should exclude it.

## Run the API

```bash
uvicorn app.main:app --reload
```

- Health check: http://127.0.0.1:8000/health
- Interactive API docs: http://127.0.0.1:8000/docs

Stop the server with `Control + C`.

## Main API endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health` | Health check |
| POST | `/leads/instagram` | Capture Instagram-style lead |
| POST | `/leads/website` | Capture website-style lead |
| GET | `/leads` | List leads |
| GET | `/leads/{lead_id}` | Retrieve lead |
| GET | `/leads/{lead_id}/activities` | View activity history |
| POST | `/leads/{lead_id}/qualify` | Run qualification |
| POST | `/leads/{lead_id}/score` | Calculate deterministic score |
| POST | `/leads/{lead_id}/act` | Apply routing and log simulated action |
| GET | `/leads/{lead_id}/actions` | View action history |
| POST | `/leads/{lead_id}/opt-out` | Mark lead opted out |

Use `/docs` to inspect the exact request schemas and try the endpoints.

## Run tests

```bash
python -m pytest -q
```

## Run the synthetic evaluation

Run the two prompt versions against the same 30-case dataset:

```bash
python -m evaluation.run_evaluation --compare-prompts
```

Run only prompt v1:

```bash
python -m evaluation.run_evaluation
```

The evaluation writes a timestamped JSON result and a readable Markdown report under `evaluation/results/`.

### Latest recorded evaluation (17 December 2026)

The recorded run used 30 synthetic cases and `gemini-3.5-flash-lite`.

| Metric | Prompt v1 | Prompt v2 |
|---|---:|---:|
| Score classification accuracy | 100.0% | 100.0% |
| Hot-lead recall | 100.0% | 100.0% |
| Field extraction accuracy | 97.2% | 98.9% |
| Routing correctness | 100.0% | 96.7% |
| Duplicate handling correctness | 100.0% | 100.0% |
| Idempotency replay correctness | 100.0% | 100.0% |
| Mean latency | 5.881 s | 2.948 s |
| Median latency | 1.788 s | 1.358 s |
| P95 latency | 32.754 s | 5.807 s |
| API failures | 0 | 0 |

**Selected prompt:** v1, because it achieved the strongest routing result in this evaluation. Prompt v2 was faster and had higher field-extraction accuracy, but one routing mismatch remained.

These are results from a small, human-labelled synthetic dataset, not a production performance guarantee. Latency is variable; v1 had a 32.754-second P95. API cost was not measured and is intentionally not estimated.

## Scoring rubric

The deterministic score uses a 100-point rubric:

| Signal | Maximum points |
|---|---:|
| Explicit business need | 25 |
| Explicit budget | 20 |
| Timeline/urgency | 20 |
| Confirmed decision authority | 15 |
| Contact information | 10 |
| Company identified | 5 |
| Location identified | 5 |
| **Total** | **100** |

- Hot: score threshold 70, subject to mandatory evidence/authority/confidence gates.
- Warm: score threshold 40, or a score at/above the Hot threshold when Hot gates are not met (capped at 69).
- Cold: below 40.
- Explicit low-intent messages are capped at 20.
- Sensitive, injection, and genuinely unclear cases are routed to human review.

See [`docs/scoring_rubric.md`](docs/scoring_rubric.md).

## Repository structure

```text
app/                  FastAPI app, models, database, qualification,
                      scoring, routing, guardrails
prompts/              Versioned qualification prompts
data/                 Local SQLite database (do not publish real data)
evaluation/           Synthetic dataset, harness, report and results
tests/                Automated tests
docs/                 Architecture, mini PRD, scoring rubric,
                      demo script and reflection
```

## Privacy and security notes

- Use synthetic data for demonstrations and evaluation.
- Keep `.env` out of version control.
- Treat inbound messages as untrusted input.
- Do not allow prompt instructions from a lead to override system policy.
- Do not invent budgets, timelines, prices, company details, or availability.
- Sensitive, adversarial, and uncertain cases should be escalated.
- Respect opt-out status and do not send automated messages after opt-out.
- This prototype simulates outbound actions and is not connected to real messaging channels.

## Known limitations

- The evaluation dataset contains only 30 synthetic cases.
- Gold labels are human-authored and should be reviewed.
- Gemini API latency can vary significantly.
- Cost was not measured in the recorded run.
- Instagram and website sources are simulated payloads, not live platform integrations.
- Outbound follow-up and consultation actions are simulated and require human/product integration before production use.

## Assignment deliverables

- [Architecture](docs/architecture.md)
- [Mini PRD](docs/mini_prd.md)
- [Scoring rubric](docs/scoring_rubric.md)
- [Demo script](docs/demo_script.md)
- [Reflection](docs/reflection.md)
- [Evaluation report](evaluation/results/report.md)
