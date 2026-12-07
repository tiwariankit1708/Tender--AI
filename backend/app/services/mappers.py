"""Mappers from internal JobRecord models to stable API response contracts."""

from app.schemas.api import (
    AuditOut,
    CriterionError,
    CriterionOut,
    EvidenceOut,
    JobProgress,
    ResultsResponse,
)
from app.schemas.pipeline import CriterionStatus, JobRecord


def to_progress(job: JobRecord) -> JobProgress:
    progress = job.progress()
    finished = progress["done"] + progress["failed"]
    errors = [
        CriterionError(criterion_id=r.criterion_id, error=r.error)
        for r in job.results.values()
        if r.status == CriterionStatus.FAILED and r.error
    ]
    return JobProgress(
        job_id=job.job_id,
        tender_id=job.tender_id,
        bidder_id=job.bidder_id,
        state=job.state.value,
        message=job.message,
        total=progress["total"],
        done=progress["done"],
        failed=progress["failed"],
        pending=progress["pending"],
        percent=(
            round(100 * finished / progress["total"], 1)
            if progress["total"]
            else 0.0
        ),
        decisions=progress["decisions"],
        errors=errors,
        created_at=job.created_at,
        updated_at=job.updated_at,
    )


def to_results(job: JobRecord) -> ResultsResponse:
    items: list[CriterionOut] = []
    for criterion in job.criteria:
        result = job.results.get(criterion.id)
        ev, au = (result.evaluation, result.audit) if result else (None, None)

        reasons: list[str] = []
        if result and result.status == CriterionStatus.FAILED:
            reasons.append("failed")
        if ev and ev.decision.value == "UNCLEAR":
            reasons.append("unclear")
        if ev and ev.no_evidence:
            reasons.append("no_evidence")
        if au and not au.agrees:
            reasons.append("audit_disagreed")
        if au and au.needs_human_review:
            reasons.append("audit_flagged")

        evidence_list = result.evidence if result else []
        items.append(
            CriterionOut(
                criterion_id=criterion.id,
                category=criterion.category,
                requirement=criterion.requirement,
                mandatory=criterion.mandatory,
                source_page=criterion.source_page,
                status=result.status.value if result else "pending",
                decision=ev.decision.value if ev else None,
                reasoning=ev.reasoning if ev else None,
                provider=ev.provider if ev else None,
                model=ev.model if ev else None,
                evidence=[
                    EvidenceOut(**e.model_dump()) for e in evidence_list
                ],
                audit=AuditOut(**au.model_dump()) if au else None,
                needs_review=bool(reasons),
                review_reasons=reasons,
                ocr_used=any(e.ocr for e in evidence_list),
                error=result.error if result else None,
            )
        )

    summary = {
        **job.progress(),
        "needs_review": sum(1 for item in items if item.needs_review),
    }
    return ResultsResponse(
        job_id=job.job_id,
        tender_id=job.tender_id,
        bidder_id=job.bidder_id,
        state=job.state.value,
        summary=summary,
        results=items,
    )
