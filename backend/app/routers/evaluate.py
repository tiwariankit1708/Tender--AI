"""Job-based evaluation start endpoint (Day 12)."""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.core.deps import get_job_store, get_pipeline
from app.schemas.api import EvaluateRequest, JobCreated
from app.services.vectorstore import document_exists

router = APIRouter(tags=["evaluation-jobs"])


@router.post("/evaluate/{tender_id}", response_model=JobCreated, status_code=202)
async def start_evaluation(
    tender_id: str,
    body: EvaluateRequest,
    background: BackgroundTasks,
    store=Depends(get_job_store),
    pipeline=Depends(get_pipeline),
):
    """Validate tender and bidder documents, deduplicate, and enqueue evaluation."""
    if not document_exists(tender_id, "tender"):
        raise HTTPException(
            404, f"Tender {tender_id} not found or has no ingested text"
        )
    if not document_exists(body.bidder_id, "bid"):
        raise HTTPException(
            404,
            f"Bidder document {body.bidder_id} not found or has no ingested text",
        )

    existing = store.find_active(tender_id, body.bidder_id)
    if existing:
        return JobCreated(
            job_id=existing.job_id,
            state=existing.state.value,
            already_exists=True,
            status_url=f"/jobs/{existing.job_id}",
        )

    job = store.create(tender_id, body.bidder_id)
    background.add_task(pipeline.run, job.job_id)
    return JobCreated(
        job_id=job.job_id,
        state=job.state.value,
        status_url=f"/jobs/{job.job_id}",
    )
