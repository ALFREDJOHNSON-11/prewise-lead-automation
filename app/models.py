
from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, EmailStr, Field, ConfigDict


class LeadSource(str, Enum):
    INSTAGRAM = "instagram"
    WEBSITE = "website"


class LeadScore(str, Enum):
    HOT = "Hot"
    WARM = "Warm"
    COLD = "Cold"


class LeadStatus(str, Enum):
    NEW = "New"
    QUALIFYING = "Qualifying"
    SCORED = "Scored"
    FOLLOW_UP_SENT = "Follow-up Sent"
    HANDED_OVER = "Handed Over"
    CLOSED = "Closed"
    OPTED_OUT = "Opted-out"


class LeadInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    source: LeadSource
    external_id: Optional[str] = None
    name: str = Field(min_length=1, max_length=150)
    email: Optional[EmailStr] = None
    phone: Optional[str] = Field(default=None, max_length=30)
    message: str = Field(min_length=1, max_length=5000)


class Qualification(BaseModel):
    need: Optional[str] = None
    budget: Optional[str] = None
    timeline: Optional[str] = None
    decision_maker: Optional[bool] = None
    company: Optional[str] = None
    location: Optional[str] = None
    confidence: float = Field(default=0.0, ge=0, le=1)


class LeadRecord(BaseModel):
    id: str
    source: LeadSource
    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    message: str
    qualification: Qualification = Field(
        default_factory=Qualification
    )
    score: Optional[LeadScore] = None
    reason: Optional[str] = None
    confidence: float = Field(default=0.0, ge=0, le=1)
    status: LeadStatus = LeadStatus.NEW
    owner: Optional[str] = None
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
