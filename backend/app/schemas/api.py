"""API request and response schemas for job-based evaluation (Day 12)."""

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class EvaluateRequest(BaseModel):
    bidder_id: str = Field(min_length=1, max_length=100)


class JobCreated(BaseModel):
    job_id: str
    state: str
    already_exists: bool = False
    status_url: str


class CriterionError(BaseModel):
    criterion_id: str
    error: str


class JobProgress(BaseModel):
    job_id: str
    tender_id: str
    bidder_id: str
    state: str
    message: Optional[str] = None
    total: int
    done: int
    failed: int
    pending: int
    percent: float
    decisions: dict[str, int]
    errors: list[CriterionError]
    created_at: datetime
    updated_at: datetime


class EvidenceOut(BaseModel):
    chunk_id: str
    document_id: str
    page: Optional[int] = None
    text: str
    similarity: Optional[float] = None
    ocr: bool = False


class AuditOut(BaseModel):
    agrees: bool
    findings: str
    needs_human_review: bool
    provider: str
    model: str


class CriterionOut(BaseModel):
    criterion_id: str
    category: str
    requirement: str
    mandatory: bool
    source_page: Optional[int] = None
    status: str
    decision: Optional[str] = None
    reasoning: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    evidence: list[EvidenceOut]
    audit: Optional[AuditOut] = None
    needs_review: bool
    review_reasons: list[str]
    ocr_used: bool
    error: Optional[str] = None


class ResultsResponse(BaseModel):
    job_id: str
    tender_id: str
    bidder_id: str
    state: str
    summary: dict
    results: list[CriterionOut]
