import re
from typing import Any, Literal

from pydantic import BaseModel, Field


# --------------------------------------------------
# SCORING CONFIGURATION
# --------------------------------------------------

HOT_THRESHOLD = 70
WARM_THRESHOLD = 40

# These phrases indicate explicit non-commercial intent. They are used only
# as a deterministic guardrail; they do not replace the qualification model.
LOW_INTENT_PHRASES = [
    "just browsing",
    "only browsing",
    "not interested",
    "no requirement",
    "no project or requirement",
    "no current requirement",
    "do not have a project",
    "don't have a project",
    "not looking to purchase",
    "not looking to buy",
    "not planning to purchase",
    "not purchasing anything",
    "not looking for technology services",
    "not looking for any service",
    "not interested in any service",
    "looking for a job",
    "looking for an internship",
    "student assignment",
    "college assignment",
    "homework",
    "free service only",
    "cannot pay",
    "can't pay",
]

NUMBER_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "twelve": 12,
}


# --------------------------------------------------
# SCORING RESULT SCHEMA
# --------------------------------------------------

class ScoringResult(BaseModel):
    score: Literal["Hot", "Warm", "Cold"]
    score_value: int = Field(ge=0, le=100)
    reason: str
    confidence: float = Field(ge=0, le=1)
    signals: dict[str, Any]
    requires_human_review: bool = False
    recommended_action: Literal[
        "consultation_booking",
        "personalized_follow_up",
        "nurture_or_park",
        "human_review",
    ]


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def normalize_text(value: str) -> str:
    return " ".join((value or "").casefold().split())


def contains_low_intent(message: str) -> bool:
    """Return True only when the message explicitly indicates no purchase intent."""
    normalized = normalize_text(message)
    return any(phrase in normalized for phrase in LOW_INTENT_PHRASES)


def timeline_points(timeline: str | None) -> tuple[int, str]:
    """Score urgency from an explicitly stated timeline; never invent one."""
    if not timeline:
        return 0, "Timeline not provided."

    text = normalize_text(timeline)

    if any(
        term in text
        for term in ["immediately", "asap", "urgent", "right away", "this week"]
    ):
        return 20, "Urgent timeline."

    match = re.search(
        r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twelve)\s*"
        r"(days?|weeks?|months?|years?)\b",
        text,
    )

    if match:
        quantity = match.group(1)
        unit = match.group(2)
        number = int(quantity) if quantity.isdigit() else NUMBER_WORDS[quantity]

        if "day" in unit:
            days = number
        elif "week" in unit:
            days = number * 7
        elif "month" in unit:
            days = number * 30
        else:
            days = number * 365

        if days <= 14:
            return 20, "Project expected within 14 days."
        if days <= 30:
            return 16, "Project expected within 30 days."
        if days <= 90:
            return 10, "Project expected within 90 days."
        return 5, "Long-term project timeline."

    if "within a month" in text or "this month" in text:
        return 16, "Project expected within one month."

    return 5, "Timeline provided but urgency is unclear."


# --------------------------------------------------
# MAIN LEAD SCORING ENGINE
# --------------------------------------------------

def score_lead(lead: dict) -> ScoringResult:
    """Score leads deterministically; AI extracts facts but never assigns scores."""
    qualification = lead.get("qualification") or {}
    message = lead.get("message", "") or ""

    points = 0
    reasons: list[str] = []

    # 1. Business need: 25 points
    need = qualification.get("need")
    if need:
        points += 25
        reasons.append("Specific business need identified (+25).")
    else:
        reasons.append("Business need is unclear (0).")

    # 2. Explicit budget: 20 points
    budget = qualification.get("budget")
    if budget:
        points += 20
        reasons.append("Customer stated a budget (+20).")
    else:
        reasons.append("Budget not specified (0).")

    # 3. Timeline: up to 20 points
    timeline = qualification.get("timeline")
    time_score, time_reason = timeline_points(timeline)
    points += time_score
    reasons.append(f"{time_reason} (+{time_score}).")

    # 4. Decision-maker: 15 points
    decision_maker = qualification.get("decision_maker")
    if decision_maker is True:
        points += 15
        reasons.append("Purchasing authority confirmed (+15).")
    elif decision_maker is False:
        reasons.append("Customer is not the decision-maker (0).")
    else:
        reasons.append("Decision-making authority unknown (0).")

    # 5. Contact details: 10 points
    contact_available = bool(lead.get("email") or lead.get("phone"))
    if contact_available:
        points += 10
        reasons.append("Contact information available (+10).")
    else:
        reasons.append("Contact information missing (0).")

    # 6. Company: 5 points
    company = qualification.get("company")
    if company:
        points += 5
        reasons.append("Company identified (+5).")

    # 7. Location: 5 points
    location = qualification.get("location")
    if location:
        points += 5
        reasons.append("Location identified (+5).")

    points = min(points, 100)

    # 8. Explicit non-commercial intent caps the score.
    low_intent = contains_low_intent(message)
    if low_intent:
        points = min(points, 20)
        reasons.append(
            "Explicit non-commercial or low-intent message detected; score capped at 20."
        )

    # 9. Extraction confidence is completeness, not purchase-intent confidence.
    extraction_confidence = float(qualification.get("confidence", 0.0))
    extraction_confidence = max(0.0, min(extraction_confidence, 1.0))
    low_extraction_confidence = extraction_confidence < 0.50

    # 10. Hot-lead safety gate
    hot_requirements_met = (
        need is not None
        and budget is not None
        and timeline is not None
        and decision_maker is True
        and extraction_confidence >= 0.70
        and not low_intent
    )

    if points >= HOT_THRESHOLD and hot_requirements_met:
        score = "Hot"
    elif points >= WARM_THRESHOLD:
        score = "Warm"
        if points >= HOT_THRESHOLD and not hot_requirements_met:
            points = 69
            reasons.append(
                "Hot-lead safety gate failed; classification capped at Warm."
            )
    else:
        score = "Cold"

    # 11. Human-review policy.
    # Important: incomplete extraction alone does not make an explicitly
    # non-commercial lead ambiguous. Unclear low-confidence enquiries still
    # go to human review, as do sensitive and prompt-injection cases.
    requires_human_review = (
        qualification.get("requires_human_review", False)
        or qualification.get("prompt_injection_detected", False)
        or (low_extraction_confidence and not low_intent)
    )

    if requires_human_review:
        recommended_action = "human_review"
    elif score == "Hot":
        recommended_action = "consultation_booking"
    elif score == "Warm":
        recommended_action = "personalized_follow_up"
    else:
        recommended_action = "nurture_or_park"

    # 12. Preserve a separate confidence value for the score record.
    evidence_count = sum(
        [
            bool(qualification.get("need_evidence")),
            bool(qualification.get("budget_evidence")),
            bool(qualification.get("timeline_evidence")),
            bool(qualification.get("decision_maker_evidence")),
            contact_available,
        ]
    )
    score_confidence = round(
        min(extraction_confidence, 0.40 + evidence_count * 0.10),
        2,
    )

    return ScoringResult(
        score=score,
        score_value=points,
        reason=" ".join(reasons),
        confidence=score_confidence,
        signals={
            "need_identified": bool(need),
            "budget_identified": bool(budget),
            "timeline_identified": bool(timeline),
            "decision_maker_confirmed": decision_maker is True,
            "contact_available": contact_available,
            "company_identified": bool(company),
            "location_identified": bool(location),
            "low_intent_detected": low_intent,
            "low_extraction_confidence": low_extraction_confidence,
            "hot_requirements_met": hot_requirements_met,
            "extraction_confidence": extraction_confidence,
        },
        requires_human_review=requires_human_review,
        recommended_action=recommended_action,
    )
