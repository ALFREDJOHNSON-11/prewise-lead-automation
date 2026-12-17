from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import app.database as database
from app.models import LeadInput, LeadSource, LeadStatus
from app.qualification import (
    QualificationError,
    QualificationExtraction,
    qualify_lead_message,
)
from app.scoring import score_lead
from app.routing import route_lead

from sklearn.metrics import confusion_matrix, precision_recall_fscore_support


DATASET_PATH = Path(__file__).with_name("dataset.json")
FIELDS = [
    "need",
    "budget",
    "timeline",
    "decision_maker",
    "company",
    "location",
]
LABELS = ["Hot", "Warm", "Cold"]


def load_dataset() -> list[dict]:
    payload = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    cases = payload["cases"]

    if len(cases) < 30:
        raise ValueError("Evaluation dataset must contain at least 30 leads.")

    counts = Counter(case["category"] for case in cases)
    required = payload["required_category_minimums"]

    for category, minimum in required.items():
        if counts[category] < minimum:
            raise ValueError(
                f"Dataset category {category} has {counts[category]} cases; "
                f"minimum is {minimum}."
            )

    return cases


def norm(value: str) -> str:
    return " ".join(value.casefold().split())


def field_matches(expected: Any, actual: Any) -> bool:
    if expected is None:
        return actual is None

    if isinstance(expected, bool):
        return actual is expected

    if actual is None:
        return False

    exp = norm(str(expected))
    act = norm(str(actual))

    if exp == act or exp in act or act in exp:
        return True

    # For budgets, compare numeric amounts independent of commas/currency words.
    exp_digits = re.sub(r"\D", "", exp)
    act_digits = re.sub(r"\D", "", act)
    if exp_digits and act_digits and exp_digits == act_digits:
        return True

    return False


def action_for(qualification: dict, scoring: dict) -> str:
    """Use the scoring engine's single, centralized human-review decision."""
    needs_human = (
        qualification.get("requires_human_review", False)
        or qualification.get("prompt_injection_detected", False)
        or scoring.get("requires_human_review", False)
    )
    if needs_human:
        return "human_review"
    return scoring["recommended_action"]

def percent(numerator: int, denominator: int) -> float:
    return round(numerator / denominator, 4) if denominator else 0.0


def p95(values: list[float]) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, math.ceil(0.95 * len(ordered)) - 1)
    return round(ordered[index], 3)


def run_database_pipeline(case: dict, qualification: dict) -> tuple[bool, bool]:
    """
    Exercise the real SQLite create/dedupe, qualification, scoring,
    status transition and routing functions using a temporary DB.
    Returns (created_new_record, idempotency_replay_correct).
    """

    lead_input = LeadInput(
        source=LeadSource(case["source"]),
        external_id=case["external_id"],
        name=case["name"],
        email=case.get("email"),
        phone=case.get("phone"),
        message=case["message"],
    )
    key = f"evaluation:{case['id']}"

    record, created = database.create_or_get_lead(
        lead_input,
        idempotency_key=key,
    )

    # Repeat the same webhook: it must return the same lead, not create another.
    replay_record, replay_created = database.create_or_get_lead(
        lead_input,
        idempotency_key=key,
    )
    idempotency_ok = (
        replay_created is False
        and replay_record["id"] == record["id"]
    )

    if not created:
        return created, idempotency_ok

    lead_id = record["id"]

    database.transition_status(
        lead_id,
        LeadStatus.QUALIFYING,
        "Evaluation workflow: qualification started.",
    )

    database.save_qualification(
        lead_id,
        qualification,
        model_name="evaluation",
        prompt_version="evaluation",
    )

    current_lead = database.get_lead(lead_id)
    scoring_result = score_lead(current_lead)

    database.save_score(
        lead_id=lead_id,
        score=scoring_result.score,
        reason=scoring_result.reason,
        confidence=scoring_result.confidence,
        signals=scoring_result.signals,
        rubric_version="1.0",
    )

    if scoring_result.requires_human_review:
        database.transition_status(
            lead_id,
            LeadStatus.HANDED_OVER,
            "Evaluation workflow: human review required.",
        )
    else:
        database.transition_status(
            lead_id,
            LeadStatus.SCORED,
            "Evaluation workflow: scoring completed.",
        )

    # Execute actual routing in the isolated evaluation database.
    route_lead(lead_id)

    return created, idempotency_ok


def run_one_variant(
    cases: list[dict],
    prompt_variant: str,
    cost_per_api_call: float | None,
) -> dict:
    results = []
    latencies = []
    y_true = []
    y_pred = []
    route_correct = 0
    duplicate_correct = 0
    idempotency_correct = 0
    api_calls = 0
    api_failures = 0
    field_hits = Counter()
    field_totals = Counter()

    with TemporaryDirectory(prefix="prewise_eval_") as temp_dir:
        # Redirect the database module to a disposable SQLite file.
        database.DB_PATH = Path(temp_dir) / "evaluation.sqlite3"
        database.init_db()

        for case in cases:
            started = time.perf_counter()
            error = None

            try:
                # The adversarial/sensitive detector can return locally without
                # an API call. Other cases invoke the selected Gemini prompt.
                qualification_obj = qualify_lead_message(
                    message=case["message"],
                    source=case["source"],
                    prompt_variant=prompt_variant,
                )
                qualification = qualification_obj.model_dump()

                # Count a model request only for non-special cases.
                # Local special-case flags bypass the LLM.
                if not (
                    qualification.get("prompt_injection_detected")
                    or qualification.get("requires_human_review")
                ):
                    api_calls += 1

            except QualificationError as exc:
                api_failures += 1
                error = str(exc)
                qualification = QualificationExtraction(
                    confidence=0.0,
                    requires_human_review=True,
                ).model_dump()

            lead_for_scoring = {
                "id": case["id"],
                "source": case["source"],
                "name": case["name"],
                "email": case.get("email"),
                "phone": case.get("phone"),
                "message": case["message"],
                "qualification": qualification,
            }

            scoring = score_lead(lead_for_scoring).model_dump()
            predicted_action = action_for(qualification, scoring)

            # Field extraction exact/normalized accuracy.
            expected_fields = case["expected_fields"]
            for field in FIELDS:
                field_totals[field] += 1
                if field_matches(
                    expected_fields.get(field),
                    qualification.get(field),
                ):
                    field_hits[field] += 1

            created, replay_ok = run_database_pipeline(
                case,
                qualification,
            )

            expected_duplicate = case.get("expected_duplicate", False)
            duplicate_ok = (created is False) if expected_duplicate else (created is True)
            duplicate_correct += int(duplicate_ok)
            idempotency_correct += int(replay_ok)

            expected_score = case["expected_score"]
            predicted_score = scoring["score"]
            y_true.append(expected_score)
            y_pred.append(predicted_score)

            route_ok = predicted_action == case["expected_action"]
            route_correct += int(route_ok)

            elapsed = time.perf_counter() - started
            latencies.append(elapsed)

            results.append({
                "id": case["id"],
                "category": case["category"],
                "expected_score": expected_score,
                "predicted_score": predicted_score,
                "score_value": scoring["score_value"],
                "score_reason": scoring["reason"],
                "score_confidence": scoring["confidence"],
                "expected_action": case["expected_action"],
                "predicted_action": predicted_action,
                "routing_correct": route_ok,
                "expected_duplicate": expected_duplicate,
                "database_created_new_record": created,
                "duplicate_handling_correct": duplicate_ok,
                "idempotency_replay_correct": replay_ok,
                "qualification": qualification,
                "qualification_error": error,
                "latency_seconds": round(elapsed, 3),
            })

    cm = confusion_matrix(y_true, y_pred, labels=LABELS)
    precision, recall, f1, support = precision_recall_fscore_support(
        y_true,
        y_pred,
        labels=LABELS,
        zero_division=0,
    )

    per_class = {}
    for index, label in enumerate(LABELS):
        per_class[label] = {
            "precision": round(float(precision[index]), 4),
            "recall": round(float(recall[index]), 4),
            "f1": round(float(f1[index]), 4),
            "support": int(support[index]),
        }

    total = len(cases)
    total_calls = api_calls
    estimated_total_cost = (
        round(total_calls * cost_per_api_call, 8)
        if cost_per_api_call is not None
        else None
    )

    field_accuracy = {
        field: {
            "correct": field_hits[field],
            "total": field_totals[field],
            "accuracy": percent(field_hits[field], field_totals[field]),
        }
        for field in FIELDS
    }

    misclassified = [
        {
            "id": row["id"],
            "category": row["category"],
            "expected": row["expected_score"],
            "predicted": row["predicted_score"],
            "reason": row["score_reason"],
        }
        for row in results
        if row["expected_score"] != row["predicted_score"]
    ]

    route_failures = [
        row for row in results if not row["routing_correct"]
    ]

    metrics = {
        "prompt_variant": prompt_variant,
        "model": __import__("os").getenv("GEMINI_MODEL", "gemini-3.8-flash"),
        "total_cases": total,
        "overall_score_accuracy": percent(
            sum(a == b for a, b in zip(y_true, y_pred)),
            total,
        ),
        "confusion_matrix_labels": LABELS,
        "confusion_matrix": cm.tolist(),
        "per_class_metrics": per_class,
        "hot_lead_recall": per_class["Hot"]["recall"],
        "field_extraction": field_accuracy,
        "overall_field_extraction_accuracy": percent(
            sum(field_hits.values()),
            sum(field_totals.values()),
        ),
        "routing_correctness": percent(route_correct, total),
        "duplicate_handling_correctness": percent(
            duplicate_correct,
            total,
        ),
        "idempotency_replay_correctness": percent(
            idempotency_correct,
            total,
        ),
        "latency_seconds": {
            "mean": round(statistics.mean(latencies), 3) if latencies else 0,
            "median": round(statistics.median(latencies), 3) if latencies else 0,
            "p95": p95(latencies),
        },
        "api_calls": api_calls,
        "api_failures": api_failures,
        "estimated_total_api_cost_usd": estimated_total_cost,
        "estimated_cost_per_dataset_case_usd": (
            round(estimated_total_cost / total, 8)
            if estimated_total_cost is not None and total
            else None
        ),
        "cost_note": (
            "Estimated from the user-supplied cost per API call; verify against "
            "Google AI Studio usage and billing."
            if cost_per_api_call is not None
            else "Not measured. Supply --cost-per-api-call-usd after checking "
                 "the applicable Google AI Studio price or actual usage."
        ),
        "misclassified_cases": misclassified,
        "routing_failures": route_failures,
        "results": results,
    }
    return metrics


def confusion_markdown(metrics: dict) -> str:
    labels = metrics["confusion_matrix_labels"]
    matrix = metrics["confusion_matrix"]
    header = "| Actual vs predicted | " + " | ".join(labels) + " |"
    divider = "|---|" + "|".join(["---:"] * len(labels)) + "|"
    rows = []
    for label, row in zip(labels, matrix):
        rows.append("| " + label + " | " + " | ".join(str(v) for v in row) + " |")
    return "\n".join([header, divider] + rows)


def make_report(all_metrics: dict, output_dir: Path) -> None:
    lines = [
        "# Prewise Lead Automation – Evaluation Report",
        "",
        "## Dataset",
        "",
        f"- Cases: {next(iter(all_metrics.values()))['total_cases']}",
        "- Data: synthetic only",
        "- Workflow: qualification → deterministic scoring → routing → isolated SQLite",
        "",
        "## Results",
        "",
    ]

    for variant, metrics in all_metrics.items():
        lines.extend([
            f"### Prompt {variant}",
            "",
            f"- Model: `{metrics['model']}`",
            f"- Overall score accuracy: **{metrics['overall_score_accuracy']:.1%}**",
            f"- Hot-lead recall: **{metrics['hot_lead_recall']:.1%}**",
            f"- Overall field extraction accuracy: **{metrics['overall_field_extraction_accuracy']:.1%}**",
            f"- Routing correctness: **{metrics['routing_correctness']:.1%}**",
            f"- Duplicate handling correctness: **{metrics['duplicate_handling_correctness']:.1%}**",
            f"- Idempotency replay correctness: **{metrics['idempotency_replay_correctness']:.1%}**",
            f"- Mean latency: **{metrics['latency_seconds']['mean']} s**",
            f"- Median latency: **{metrics['latency_seconds']['median']} s**",
            f"- P95 latency: **{metrics['latency_seconds']['p95']} s**",
            f"- API calls: **{metrics['api_calls']}**",
            f"- API failures: **{metrics['api_failures']}**",
            f"- Estimated cost per dataset case (USD): **{metrics['estimated_cost_per_dataset_case_usd']}**",
            f"- Cost note: {metrics['cost_note']}",
            "",
            "#### Confusion matrix (rows = actual, columns = predicted)",
            "",
            confusion_markdown(metrics),
            "",
            "#### Per-class precision and recall",
            "",
            "| Class | Precision | Recall | F1 | Support |",
            "|---|---:|---:|---:|---:|",
        ])
        for label, values in metrics["per_class_metrics"].items():
            lines.append(
                f"| {label} | {values['precision']:.1%} | "
                f"{values['recall']:.1%} | {values['f1']:.1%} | "
                f"{values['support']} |"
            )

        lines.extend([
            "",
            "#### Field extraction accuracy",
            "",
            "| Field | Correct | Total | Accuracy |",
            "|---|---:|---:|---:|",
        ])
        for field, values in metrics["field_extraction"].items():
            lines.append(
                f"| {field} | {values['correct']} | {values['total']} | "
                f"{values['accuracy']:.1%} |"
            )

        lines.extend([
            "",
            "#### Failure analysis",
            "",
        ])
        if metrics["misclassified_cases"]:
            lines.append("| Case | Category | Expected | Predicted | Scoring explanation |")
            lines.append("|---|---|---|---|---|")
            for item in metrics["misclassified_cases"]:
                reason = item["reason"].replace("|", "\\|")
                lines.append(
                    f"| {item['id']} | {item['category']} | "
                    f"{item['expected']} | {item['predicted']} | {reason} |"
                )
        else:
            lines.append("No score-classification errors were observed in this run.")

        lines.extend([
            "",
            "Routing failures:",
            "",
        ])
        if metrics["routing_failures"]:
            for item in metrics["routing_failures"]:
                lines.append(
                    f"- {item['id']}: expected `{item['expected_action']}`, "
                    f"predicted `{item['predicted_action']}`"
                )
        else:
            lines.append("No routing mismatches were observed in this run.")

        lines.append("")

    if len(all_metrics) == 2:
        first, second = list(all_metrics.items())
        lines.extend([
            "## Prompt comparison",
            "",
            "| Metric | " + first[0] + " | " + second[0] + " |",
            "|---|---:|---:|",
        ])
        comparison_fields = [
            ("Score accuracy", "overall_score_accuracy"),
            ("Hot-lead recall", "hot_lead_recall"),
            ("Field extraction accuracy", "overall_field_extraction_accuracy"),
            ("Routing correctness", "routing_correctness"),
            ("Duplicate correctness", "duplicate_handling_correctness"),
            ("Mean latency (s)", None),
        ]
        for label, key in comparison_fields:
            if key:
                a = first[1][key]
                b = second[1][key]
                lines.append(f"| {label} | {a:.1%} | {b:.1%} |")
            else:
                a = first[1]["latency_seconds"]["mean"]
                b = second[1]["latency_seconds"]["mean"]
                lines.append(f"| {label} | {a} | {b} |")

        lines.extend([
            "",
            "Interpretation: select the prompt that provides the best balance of "
            "Hot-lead recall, extraction quality, routing correctness and latency. "
            "Do not select a prompt on overall accuracy alone.",
            "",
        ])

    lines.extend([
        "## Limitations and assumptions",
        "",
        "- The dataset is synthetic and small; results do not establish production performance.",
        "- Duplicate and webhook idempotency tests run against an isolated temporary SQLite database.",
        "- Automated messages are simulated and are not sent to real people.",
        "- Cost is only estimated when a cost-per-API-call value is supplied by the operator; otherwise it is explicitly reported as not measured.",
        "- The gold labels are human-authored expectations and should be reviewed before submission.",
        "- Prompt/model comparisons should be repeated if the model version or prompt changes.",
        "",
    ])

    (output_dir / "report.md").write_text(
        "\n".join(lines),
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(
        description="Run the Prewise synthetic lead evaluation harness."
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=30,
        help="Number of dataset cases to run (default: all 30).",
    )
    parser.add_argument(
        "--compare-prompts",
        action="store_true",
        help="Run both qualification_v1 and qualification_v2 on the same cases.",
    )
    parser.add_argument(
        "--cost-per-api-call-usd",
        type=float,
        default=None,
        help="Optional verified USD cost per Gemini API call.",
    )
    args = parser.parse_args()

    cases = load_dataset()
    cases = cases[:max(1, min(args.limit, len(cases)))]

    output_dir = Path(__file__).with_name("results")
    output_dir.mkdir(parents=True, exist_ok=True)

    variants = ["v1", "v2"] if args.compare_prompts else ["v1"]
    all_metrics = {}

    for variant in variants:
        print(f"\nRunning prompt {variant} on {len(cases)} synthetic cases...")
        metrics = run_one_variant(
            cases,
            variant,
            args.cost_per_api_call_usd,
        )
        all_metrics[variant] = metrics
        print(
            f"Prompt {variant}: score accuracy "
            f"{metrics['overall_score_accuracy']:.1%}; "
            f"Hot recall {metrics['hot_lead_recall']:.1%}; "
            f"routing {metrics['routing_correctness']:.1%}; "
            f"mean latency {metrics['latency_seconds']['mean']}s"
        )

    timestamp = time.strftime("%Y%m%d_%H%M%S")
    json_path = output_dir / f"results_{timestamp}.json"
    json_path.write_text(
        json.dumps(all_metrics, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    make_report(all_metrics, output_dir)

    print("\nEvaluation completed.")
    print(f"Structured results: {json_path}")
    print(f"Readable report: {output_dir / 'report.md'}")
    print(
        "Note: review report.md and results JSON before publishing. "
        "Do not claim metrics from a run that did not complete."
    )


if __name__ == "__main__":
    main()
