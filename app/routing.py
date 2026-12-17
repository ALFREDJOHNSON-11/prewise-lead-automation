from app.database import get_lead, create_action, transition_status
from app.models import LeadStatus
from app.qualification import detect_special_case
from app.scoring import contains_low_intent


# ==================================================
# APPROVED MESSAGE TEMPLATES
# ==================================================

def hot_message(qualification: dict) -> str:
    need = qualification.get("need") or "your project"
    return (
        f"Thank you for enquiring about {need}. "
        "We would be happy to arrange a consultation "
        "to understand your requirements. "
        "What days and times generally work for you? "
        "No appointment has been booked yet."
    )


def warm_message(qualification: dict) -> str:
    need = qualification.get("need") or "your enquiry"
    budget = qualification.get("budget")
    timeline = qualification.get("timeline")

    message = f"Thank you for reaching out about {need}."

    if budget:
        message += f" We noted your stated budget of {budget}."
    if timeline:
        message += f" We also noted your timeline of {timeline}."
    if qualification.get("decision_maker") is None:
        message += " Could you confirm who will approve the project?"

    message += " Please share any additional details when convenient."
    return message


# ==================================================
# HUMAN HANDOVER
# ==================================================

def handover_lead(lead: dict, reason: str) -> dict:
    lead_id = lead["id"]
    current_status = LeadStatus(lead["status"])

    if current_status != LeadStatus.HANDED_OVER:
        updated_lead = transition_status(
            lead_id,
            LeadStatus.HANDED_OVER,
            reason,
        )
    else:
        updated_lead = lead

    action, created = create_action(
        lead_id=lead_id,
        action_type="human_handover",
        message=None,
        delivery_status="handed_over",
        idempotency_key=f"{lead_id}:human_handover:v1",
    )

    return {
        "action": action,
        "created": created,
        "lead": updated_lead,
        "recommended_action": "human_review",
        "reason": reason,
    }


# ==================================================
# MAIN ROUTING ENGINE
# ==================================================

def route_lead(lead_id: str) -> dict:
    """Route a scored lead; all outbound messages remain simulated."""
    lead = get_lead(lead_id)
    if lead is None:
        raise ValueError("Lead not found.")

    status = LeadStatus(lead["status"])

    # 1. Opt-out and closed-lead protection
    if status == LeadStatus.OPTED_OUT:
        return {
            "action": None,
            "created": False,
            "recommended_action": "blocked",
            "reason": "Lead has opted out. No message sent.",
        }

    if status == LeadStatus.CLOSED:
        raise ValueError("Closed leads cannot be automatically routed.")

    qualification = lead.get("qualification") or {}
    message = lead.get("message", "") or ""

    # 2. Safety and uncertainty checks
    injection, sensitive = detect_special_case(message)
    extraction_confidence = float(qualification.get("confidence", 0.0))
    low_extraction_confidence = extraction_confidence < 0.50
    explicit_low_intent = contains_low_intent(message)

    # Confidence here means extraction completeness. For a clearly
    # non-commercial message, low completeness is expected and is not itself
    # a reason to hand over. For unclear low-confidence messages, it is.
    low_confidence_requires_review = (
        low_extraction_confidence and not explicit_low_intent
    )

    requires_review = (
        injection
        or sensitive
        or qualification.get("requires_human_review", False)
        or qualification.get("prompt_injection_detected", False)
        or low_confidence_requires_review
    )

    if requires_review:
        if injection:
            reason = "Prompt injection detected."
        elif sensitive:
            reason = "Sensitive enquiry requires immediate human handling."
        elif low_confidence_requires_review:
            reason = "Low extraction confidence; customer intent is unclear."
        else:
            reason = "Qualification guardrail requires human review."

        result = handover_lead(lead, reason)
        return {
            "success": True,
            "delivery_mode": "human_handover",
            **result,
        }

    # 3. Check scoring status before normal automated routing
    if status not in {LeadStatus.SCORED, LeadStatus.FOLLOW_UP_SENT}:
        raise ValueError("Lead must be scored before automated routing.")

    score = lead.get("score")
    if not score:
        raise ValueError("Lead score is missing.")

    # 4. Hot lead
    if score == "Hot":
        message_text = hot_message(qualification)
        action_type = "consultation_invitation"
        recommended_action = "consultation_booking"

    # 5. Warm lead
    elif score == "Warm":
        message_text = warm_message(qualification)
        action_type = "personalized_follow_up"
        recommended_action = "personalized_follow_up"

    # 6. Cold lead: park without sending a message
    elif score == "Cold":
        action, created = create_action(
            lead_id=lead_id,
            action_type="parked",
            message=None,
            delivery_status="parked",
            idempotency_key=f"{lead_id}:parked:v1",
        )
        return {
            "success": True,
            "action": action,
            "created": created,
            "recommended_action": "nurture_or_park",
            "delivery_mode": "parked",
            "message": "Cold lead parked. No message sent.",
            "lead": get_lead(lead_id),
        }

    else:
        raise ValueError(f"Unsupported score: {score}")

    # 7. Store a simulated automated message with an idempotency key
    action, created = create_action(
        lead_id=lead_id,
        action_type=action_type,
        message=message_text,
        delivery_status="simulated",
        idempotency_key=f"{lead_id}:{action_type}:v1",
    )

    latest_status = LeadStatus(get_lead(lead_id)["status"])
    if latest_status == LeadStatus.SCORED:
        updated_lead = transition_status(
            lead_id,
            LeadStatus.FOLLOW_UP_SENT,
            "Automated message generated and logged in simulation mode.",
        )
    else:
        updated_lead = get_lead(lead_id)

    return {
        "success": True,
        "action": action,
        "created": created,
        "recommended_action": recommended_action,
        "delivery_mode": "simulation",
        "lead": updated_lead,
    }
