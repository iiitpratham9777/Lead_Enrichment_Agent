from __future__ import annotations
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

class ContactPoint(BaseModel):
    email: str
    type: Literal["sales", "support", "contact", "general", "other"]
    source_url: str

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        v = v.lower().strip()
        if "@" not in v or "." not in v.split("@")[-1]:
            raise ValueError(f"Invalid email: {v}")
        return v

class TeamMember(BaseModel):
    name: str
    role: Optional[str] = None
    linkedin_url: Optional[str] = None
    source_url: str

class Evidence(BaseModel):
    source_url: str
    page_title: str = ""
    section: str = ""
    text: str
    evidence_type: str = "page_content"

class LeadEnrichment(BaseModel):
    domain: str
    company_name: Optional[str] = None
    overview: str = ""
    target_audience: Optional[str] = None
    contact_points: list[ContactPoint] = Field(default_factory=list)
    leadership: list[TeamMember] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.0)
    confidence_reason: str = ""
    sources: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)

class CompanyResult(BaseModel):
    domain: str
    status: Literal["success", "partial", "failed"]
    company_name: Optional[str] = None
    overview: str = ""
    target_audience: Optional[str] = None
    contact_points: list[ContactPoint] = Field(default_factory=list)
    leadership: list[TeamMember] = Field(default_factory=list)
    confidence_score: float = Field(ge=0.0, le=1.0, default=0.0)
    confidence_reason: str = ""
    sources: list[str] = Field(default_factory=list)
    metrics: dict = Field(default_factory=dict)
    errors: list[str] = Field(default_factory=list)

class RunOutput(BaseModel):
    run_id: str
    timestamp: str
    summary: dict
    companies: list[CompanyResult]
