# Prewise Evaluation Harness

This folder contains a 30-case synthetic lead dataset and a repeatable evaluation runner.

## Files to copy

- `app/qualification.py` replaces the existing qualification module. It adds an optional `prompt_variant="v1"|"v2"` argument while keeping existing calls compatible.
- `prompts/qualification_v1.txt` is the baseline prompt.
- `prompts/qualification_v2.txt` is the comparison prompt.
- `evaluation/dataset.json` contains 30 synthetic cases across the seven required categories.
- `evaluation/run_evaluation.py` runs qualification, deterministic scoring, routing, duplicate handling and idempotency checks against an isolated temporary SQLite database.

## Before running

1. Copy each file to the matching path in your existing project.
2. Keep your current `.env` key private. Do not add `.env` to GitHub.
3. Make sure `.env` contains a working `GEMINI_MODEL` and `GEMINI_API_KEY`.
4. Ensure the virtual environment is active.

## Smoke test

Run three cases first:

```bash
python -m evaluation.run_evaluation --limit 3
```

This calls Gemini for the first three non-special synthetic leads. Confirm that `evaluation/results/report.md` and a timestamped JSON file are created.

## Full required evaluation

Run all 30:

```bash
python -m evaluation.run_evaluation --limit 30
```

## Prompt comparison

Run both prompt variants against the same 30 cases:

```bash
python -m evaluation.run_evaluation --limit 30 --compare-prompts
```

This can make approximately 60 Gemini calls (some injection/sensitive cases are handled locally and bypass Gemini). Check your project's API quota before running it.

## Cost reporting

The script does not invent API pricing. If you verify a USD price per API call from your current Google AI Studio billing/pricing page, supply it:

```bash
python -m evaluation.run_evaluation --limit 30 --cost-per-api-call-usd 0.0001
```

Replace the example number with the value you have verified. Without this argument, cost is explicitly marked as not measured.

## Outputs

The script creates:

- `evaluation/results/results_<timestamp>.json`
- `evaluation/results/report.md`

The report includes:
- Overall score accuracy
- Confusion matrix for Hot/Warm/Cold
- Per-class precision, recall and F1
- Hot-lead recall
- Field-extraction accuracy for six fields
- Routing correctness
- Duplicate handling correctness
- Webhook idempotency replay correctness
- Mean, median and P95 latency
- API call count and API failures
- Failure analysis and prompt comparison, when selected

## Important evaluation caveats

- The dataset is synthetic; it does not establish production accuracy.
- Gold labels are authored expectations and should be reviewed before submission.
- The test runner uses a temporary database and does not modify your real `data/leads.db`.
- Follow-up messages are simulated; no messages are sent.
- Prompt comparison is a live model experiment and can consume API quota.
- A completed report should be reviewed for model errors before it is submitted.
