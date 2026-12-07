"""Pipeline contracts for Day 11 agent orchestration and resumable jobs."""

from datetime import datetime, timezone
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


def utcnow() -> datetime:
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc)


class JobState(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    DONE = "done"
    FAILED = "failed"


class CriterionStatus(str, Enum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"


class Decision(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNCLEAR = "UNCLEAR"


class Criterion(BaseModel):
    id: str
    category: str
    requirement: str
    mandatory: bool = True
    source_page: Optional[int] = None


class EvidenceChunk(BaseModel):
    chunk_id: str
    document_id: str
    page: Optional[int] = None
    text: str
    similarity: Optional[float] = None
    ocr: bool = False


class Evaluation(BaseModel):
    decision: Decision
    reasoning: str
    evidence_refs: list[str] = Field(default_factory=list)
    provider: str
    model: str
    no_evidence: bool = False


class Audit(BaseModel):
    agrees: bool
    findings: str
    needs_human_review: bool = False
    provider: str
    model: str


class CriterionResult(BaseModel):
    criterion_id: str
    status: CriterionStatus = CriterionStatus.PENDING
    evidence: list[EvidenceChunk] = Field(default_factory=list)
    evaluation: Optional[Evaluation] = None
    audit: Optional[Audit] = None
    error: Optional[str] = None
    attempts: int = 0
    finished_at: Optional[datetime] = None


class JobRecord(BaseModel):
    job_id: str
    tender_id: str
    bidder_id: str
    state: JobState = JobState.PENDING
    message: Optional[str] = None
    criteria: list[Criterion] = Field(default_factory=list)
    results: dict[str, CriterionResult] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)

    def progress(self) -> dict:
        total = len(self.criteria)
        done = sum(
            1 for r in self.results.values() if r.status == CriterionStatus.DONE
        )
        failed = sum(
            1 for r in self.results.values() if r.status == CriterionStatus.FAILED
        )
        decisions = {"PASS": 0, "FAIL": 0, "UNCLEAR": 0}
        for r in self.results.values():
            if r.status == CriterionStatus.DONE and r.evaluation:
                decisions[r.evaluation.decision.value] += 1
        return {
            "total": total,
            "done": done,
            "failed": failed,
            "pending": max(total - done - failed, 0),
            "decisions": decisions,
        }
