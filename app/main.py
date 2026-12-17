
import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Query,
    Response,
)

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
)

from app.database import (
    init_db,
    create_or_get_lead,
    get_lead,
    list_leads,
    get_activity_history,
    save_qualification,
    save_score,
    transition_status,
    get_action_history,
)

from app.models import (
    LeadInput,
    LeadSource,
    LeadStatus,
)

from app.qualification import (
    qualify_lead_message,
    QualificationError,
    PROMPT_VERSION,
)

from app.scoring import score_lead

from app.routing import route_lead


# ==================================================
# APPLICATION LIFECYCLE
# ==================================================

@asynccontextmanager
async def lifespan(application: FastAPI):

    init_db()

    print(
        "Prewise Lead Automation database initialized."
    )

    yield


# ==================================================
# FASTAPI APPLICATION
# ==================================================

app = FastAPI(
    title="Prewise AI Lead Automation",
    description=(
        "Agentic lead automation: Capture, Qualify, "
        "Store, Score and Act."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


# ==================================================
# INSTAGRAM INPUT SCHEMA
# ==================================================

class InstagramLeadPayload(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True
    )

    name: Optional[str] = Field(
        default=None,
        max_length=150,
    )

    username: Optional[str] = Field(
        default=None,
        max_length=150,
    )

    sender_id: Optional[str] = Field(
        default=None,
        max_length=150,
    )

    message_id: Optional[str] = Field(
        default=None,
        max_length=200,
    )

    email: Optional[EmailStr] = None

    phone: Optional[str] = Field(
        default=None,
        max_length=30,
    )

    message: str = Field(
        min_length=1,
        max_length=5000,
    )


# ==================================================
# WEBSITE INPUT SCHEMA
# ==================================================

class WebsiteLeadPayload(BaseModel):

    model_config = ConfigDict(
        str_strip_whitespace=True
    )

    name: str = Field(
        min_length=1,
        max_length=150,
    )

    email: Optional[EmailStr] = None

    phone: Optional[str] = Field(
        default=None,
        max_length=30,
    )

    submission_id: Optional[str] = Field(
        default=None,
        max_length=200,
    )

    service: Optional[str] = Field(
        default=None,
        max_length=300,
    )

    budget: Optional[str] = Field(
        default=None,
        max_length=200,
    )

    timeline: Optional[str] = Field(
        default=None,
        max_length=200,
    )

    message: str = Field(
        min_length=1,
        max_length=5000,
    )


# ==================================================
# COMMON LEAD STORAGE FUNCTION
# ==================================================

def save_lead(
    lead: LeadInput,
    idempotency_key: Optional[str],
    response: Response,
):

    try:

        record, created = create_or_get_lead(
            lead,
            idempotency_key=idempotency_key,
        )

        response.status_code = (
            201 if created else 200
        )

        return {
            "success": True,
            "created": created,
            "message": (
                "New lead captured successfully."
                if created
                else "Existing lead identified. "
                     "No duplicate created."
            ),
            "lead": record,
        }

    except ValueError as exc:

        raise HTTPException(
            status_code=409,
            detail={
                "error": "Lead requires conflict resolution.",
                "message": str(exc),
                "action": "Human review required.",
            },
        ) from exc

    except Exception as exc:

        raise HTTPException(
            status_code=503,
            detail="Lead storage temporarily unavailable.",
        ) from exc


# ==================================================
# HEALTH CHECK
# ==================================================

@app.get(
    "/health",
    tags=["System"],
)
def health_check():

    return {
        "status": "healthy",
        "application": "Prewise AI Lead Automation",
        "version": "1.0.0",
    }


# ==================================================
# INSTAGRAM LEAD CAPTURE
# ==================================================

@app.post(
    "/leads/instagram",
    tags=["Lead Capture"],
)
def capture_instagram_lead(
    payload: InstagramLeadPayload,
    response: Response,

    idempotency_key: Optional[str] = Header(
        default=None,
        alias="Idempotency-Key",
    ),
):

    name = (
        payload.name
        or payload.username
        or payload.sender_id
        or "Instagram Lead"
    )

    external_id = payload.message_id

    effective_key = idempotency_key

    if not effective_key and external_id:

        effective_key = (
            f"instagram:{external_id}"
        )

    lead = LeadInput(
        source=LeadSource.INSTAGRAM,
        external_id=external_id,
        name=name,
        email=payload.email,
        phone=payload.phone,
        message=payload.message,
    )

    return save_lead(
        lead,
        effective_key,
        response,
    )


# ==================================================
# WEBSITE LEAD CAPTURE
# ==================================================

@app.post(
    "/leads/website",
    tags=["Lead Capture"],
)
def capture_website_lead(
    payload: WebsiteLeadPayload,
    response: Response,

    idempotency_key: Optional[str] = Header(
        default=None,
        alias="Idempotency-Key",
    ),
):

    message_parts = [
        payload.message
    ]

    if payload.service:

        message_parts.append(
            f"Service requested: {payload.service}"
        )

    if payload.budget:

        message_parts.append(
            f"Stated budget: {payload.budget}"
        )

    if payload.timeline:

        message_parts.append(
            f"Stated timeline: {payload.timeline}"
        )

    external_id = payload.submission_id

    effective_key = idempotency_key

    if not effective_key and external_id:

        effective_key = (
            f"website:{external_id}"
        )

    lead = LeadInput(
        source=LeadSource.WEBSITE,
        external_id=external_id,
        name=payload.name,
        email=payload.email,
        phone=payload.phone,
        message="\n".join(message_parts),
    )

    return save_lead(
        lead,
        effective_key,
        response,
    )


# ==================================================
# CRM: GET ALL LEADS
# ==================================================

@app.get(
    "/leads",
    tags=["CRM"],
)
def get_all_leads(
    limit: int = Query(
        default=100,
        ge=1,
        le=500,
    )
):

    records = list_leads(limit)

    return {
        "total": len(records),
        "leads": records,
    }


# ==================================================
# CRM: GET ONE LEAD
# ==================================================

@app.get(
    "/leads/{lead_id}",
    tags=["CRM"],
)
def get_single_lead(lead_id: str):

    lead = get_lead(lead_id)

    if lead is None:

        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    return lead


# ==================================================
# CRM: ACTIVITY HISTORY
# ==================================================

@app.get(
    "/leads/{lead_id}/activities",
    tags=["CRM"],
)
def get_lead_activities(lead_id: str):

    lead = get_lead(lead_id)

    if lead is None:

        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    return {
        "lead_id": lead_id,
        "activities": get_activity_history(lead_id),
    }


# ==================================================
# AI QUALIFICATION
# ==================================================

@app.post(
    "/leads/{lead_id}/qualify",
    tags=["AI Qualification"],
)
def qualify_existing_lead(lead_id: str):

    lead = get_lead(lead_id)

    if lead is None:

        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    current_status = LeadStatus(
        lead["status"]
    )

    if current_status in {
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
    }:

        raise HTTPException(
            status_code=409,
            detail=(
                "Closed or opted-out leads cannot "
                "be automatically qualified."
            ),
        )

    try:

        # Call Gemini qualification agent.
        result = qualify_lead_message(
            message=lead["message"],
            source=lead["source"],
        )

        qualification_data = result.model_dump()

        # Save structured qualification and audit metadata.
        latest = save_qualification(
            lead_id=lead_id,
            qualification=qualification_data,
            model_name=os.getenv("GEMINI_MODEL"),
            prompt_version=PROMPT_VERSION,
        )

        needs_human = (
            result.requires_human_review
            or result.prompt_injection_detected
            or result.confidence < 0.50
        )

        latest_status = LeadStatus(
            latest["status"]
        )

        if needs_human:

            if latest_status in {
                LeadStatus.NEW,
                LeadStatus.QUALIFYING,
                LeadStatus.SCORED,
                LeadStatus.FOLLOW_UP_SENT,
            }:

                latest = transition_status(
                    lead_id,
                    LeadStatus.HANDED_OVER,
                    "AI qualification guardrail requires human review.",
                )

        elif latest_status == LeadStatus.NEW:

            latest = transition_status(
                lead_id,
                LeadStatus.QUALIFYING,
                "AI qualification completed successfully.",
            )

        return {
            "success": True,
            "message": (
                "Lead requires human review."
                if needs_human
                else "AI qualification completed successfully."
            ),
            "qualification": qualification_data,
            "human_review_required": needs_human,
            "lead": latest,
        }

    except QualificationError as exc:

        raise HTTPException(
            status_code=502,
            detail=(
                "AI qualification failed. "
                "The lead remains stored."
            ),
        ) from exc

    except ValueError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail="Unable to complete lead qualification.",
        ) from exc


# ==================================================
# LEAD SCORING
# ==================================================

@app.post(
    "/leads/{lead_id}/score",
    tags=["Lead Scoring"],
)
def score_existing_lead(lead_id: str):

    lead = get_lead(lead_id)

    if lead is None:

        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    current_status = LeadStatus(
        lead["status"]
    )

    if current_status in {
        LeadStatus.CLOSED,
        LeadStatus.OPTED_OUT,
        LeadStatus.HANDED_OVER,
    }:

        raise HTTPException(
            status_code=409,
            detail="Lead cannot be automatically scored.",
        )

    if current_status not in {
        LeadStatus.QUALIFYING,
        LeadStatus.SCORED,
    }:

        raise HTTPException(
            status_code=409,
            detail="Complete qualification before scoring.",
        )

    if not lead.get("qualification"):

        raise HTTPException(
            status_code=409,
            detail="Qualification data is missing.",
        )

    try:

        result = score_lead(lead)

        latest = save_score(
            lead_id=lead_id,
            score=result.score,
            reason=result.reason,
            confidence=result.confidence,
            signals=result.signals,
            rubric_version="1.0",
        )

        latest_status = LeadStatus(
            latest["status"]
        )

        needs_human = (
            result.requires_human_review
            or result.signals.get(
                "prompt_injection_detected",
                False,
            )
        )

        if needs_human:

            if latest_status in {
                LeadStatus.NEW,
                LeadStatus.QUALIFYING,
                LeadStatus.SCORED,
                LeadStatus.FOLLOW_UP_SENT,
            }:

                latest = transition_status(
                    lead_id,
                    LeadStatus.HANDED_OVER,
                    "Scoring guardrail requires human review.",
                )

            recommended_action = "human_review"

        else:

            if latest_status == LeadStatus.QUALIFYING:

                latest = transition_status(
                    lead_id,
                    LeadStatus.SCORED,
                    "Lead scoring completed.",
                )

            recommended_action = (
                result.recommended_action
            )

        return {
            "success": True,
            "message": "Lead scoring completed.",
            "scoring": result.model_dump(),
            "recommended_action": recommended_action,
            "lead": latest,
        }

    except ValueError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail="Unable to complete lead scoring.",
        ) from exc


# ==================================================
# AUTOMATED ACTION ROUTING
# ==================================================

@app.post(
    "/leads/{lead_id}/act",
    tags=["Automated Actions"],
)
def execute_lead_action(lead_id: str):

    try:

        result = route_lead(lead_id)

        return result

    except ValueError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc

    except Exception as exc:

        raise HTTPException(
            status_code=500,
            detail="Lead routing failed.",
        ) from exc


# ==================================================
# VIEW AUTOMATED ACTION HISTORY
# ==================================================

@app.get(
    "/leads/{lead_id}/actions",
    tags=["Automated Actions"],
)
def view_lead_actions(lead_id: str):

    lead = get_lead(lead_id)

    if lead is None:

        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    return {
        "lead_id": lead_id,
        "actions": get_action_history(lead_id),
    }


# ==================================================
# LEAD OPT-OUT
# ==================================================

@app.post(
    "/leads/{lead_id}/opt-out",
    tags=["Privacy and Consent"],
)
def opt_out_lead(lead_id: str):

    lead = get_lead(lead_id)

    if lead is None:

        raise HTTPException(
            status_code=404,
            detail="Lead not found.",
        )

    current_status = LeadStatus(
        lead["status"]
    )

    if current_status == LeadStatus.CLOSED:

        raise HTTPException(
            status_code=409,
            detail="Closed leads cannot be changed.",
        )

    try:

        updated = transition_status(
            lead_id,
            LeadStatus.OPTED_OUT,
            "Lead requested no further automated communication.",
        )

        return {
            "success": True,
            "message": (
                "Lead opted out. Future automated "
                "messages are blocked."
            ),
            "lead": updated,
        }

    except ValueError as exc:

        raise HTTPException(
            status_code=409,
            detail=str(exc),
        ) from exc
