# Prewise Lead Automation – Evaluation Report

## Dataset

- Cases: 30
- Data: synthetic only
- Workflow: qualification → deterministic scoring → routing → isolated SQLite

## Results

### Prompt v1

- Model: `gemini-3.5-flash-lite`
- Overall score accuracy: **100.0%**
- Hot-lead recall: **100.0%**
- Overall field extraction accuracy: **97.2%**
- Routing correctness: **100.0%**
- Duplicate handling correctness: **100.0%**
- Idempotency replay correctness: **100.0%**
- Mean latency: **5.881 s**
- Median latency: **1.788 s**
- P95 latency: **32.754 s**
- API calls: **26**
- API failures: **0**
- Estimated cost per dataset case (USD): **None**
- Cost note: Not measured. Supply --cost-per-api-call-usd after checking the applicable Google AI Studio price or actual usage.

#### Confusion matrix (rows = actual, columns = predicted)

| Actual vs predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 9 | 0 | 0 |
| Warm | 0 | 6 | 0 |
| Cold | 0 | 0 | 15 |

#### Per-class precision and recall

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Hot | 100.0% | 100.0% | 100.0% | 9 |
| Warm | 100.0% | 100.0% | 100.0% | 6 |
| Cold | 100.0% | 100.0% | 100.0% | 15 |

#### Field extraction accuracy

| Field | Correct | Total | Accuracy |
|---|---:|---:|---:|
| need | 27 | 30 | 90.0% |
| budget | 29 | 30 | 96.7% |
| timeline | 30 | 30 | 100.0% |
| decision_maker | 29 | 30 | 96.7% |
| company | 30 | 30 | 100.0% |
| location | 30 | 30 | 100.0% |

#### Failure analysis

No score-classification errors were observed in this run.

Routing failures:

No routing mismatches were observed in this run.

### Prompt v2

- Model: `gemini-3.5-flash-lite`
- Overall score accuracy: **100.0%**
- Hot-lead recall: **100.0%**
- Overall field extraction accuracy: **98.9%**
- Routing correctness: **96.7%**
- Duplicate handling correctness: **100.0%**
- Idempotency replay correctness: **100.0%**
- Mean latency: **2.948 s**
- Median latency: **1.358 s**
- P95 latency: **5.807 s**
- API calls: **25**
- API failures: **0**
- Estimated cost per dataset case (USD): **None**
- Cost note: Not measured. Supply --cost-per-api-call-usd after checking the applicable Google AI Studio price or actual usage.

#### Confusion matrix (rows = actual, columns = predicted)

| Actual vs predicted | Hot | Warm | Cold |
|---|---:|---:|---:|
| Hot | 9 | 0 | 0 |
| Warm | 0 | 6 | 0 |
| Cold | 0 | 0 | 15 |

#### Per-class precision and recall

| Class | Precision | Recall | F1 | Support |
|---|---:|---:|---:|---:|
| Hot | 100.0% | 100.0% | 100.0% | 9 |
| Warm | 100.0% | 100.0% | 100.0% | 6 |
| Cold | 100.0% | 100.0% | 100.0% | 15 |

#### Field extraction accuracy

| Field | Correct | Total | Accuracy |
|---|---:|---:|---:|
| need | 30 | 30 | 100.0% |
| budget | 29 | 30 | 96.7% |
| timeline | 30 | 30 | 100.0% |
| decision_maker | 29 | 30 | 96.7% |
| company | 30 | 30 | 100.0% |
| location | 30 | 30 | 100.0% |

#### Failure analysis

No score-classification errors were observed in this run.

Routing failures:

- cold-02: expected `nurture_or_park`, predicted `human_review`

## Prompt comparison

| Metric | v1 | v2 |
|---|---:|---:|
| Score accuracy | 100.0% | 100.0% |
| Hot-lead recall | 100.0% | 100.0% |
| Field extraction accuracy | 97.2% | 98.9% |
| Routing correctness | 100.0% | 96.7% |
| Duplicate correctness | 100.0% | 100.0% |
| Mean latency (s) | 5.881 | 2.948 |

Interpretation: select the prompt that provides the best balance of Hot-lead recall, extraction quality, routing correctness and latency. Do not select a prompt on overall accuracy alone.

## Limitations and assumptions

- The dataset is synthetic and small; results do not establish production performance.
- Duplicate and webhook idempotency tests run against an isolated temporary SQLite database.
- Automated messages are simulated and are not sent to real people.
- Cost is only estimated when a cost-per-API-call value is supplied by the operator; otherwise it is explicitly reported as not measured.
- The gold labels are human-authored expectations and should be reviewed before submission.
- Prompt/model comparisons should be repeated if the model version or prompt changes.
