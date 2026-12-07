"""Jobs router for progress polling, results retrieval, and resume (Day 12)."""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException

from app.core.deps import get_job_store, get_pipeline
from app.schemas.api import JobCreated, JobProgress, ResultsResponse
from app.schemas.pipeline import JobState
from app.services.job_store import JobNotFoundError
from app.services.mappers import to_progress, to_results

router = APIRouter(prefix="/jobs", tags=["jobs"])


def _load(store, job_id: str):
    try:
        return store.get(job_id)
    except JobNotFoundError:
        raise HTTPException(404, f"Job {job_id} not found")


@router.get("", response_model=list[JobProgress])
async def list_jobs(store=Depends(get_job_store)):
    return [to_progress(j) for j in store.list()]


@router.get("/{job_id}", response_model=JobProgress)
async def job_progress(job_id: str, store=Depends(get_job_store)):
    return to_progress(_load(store, job_id))


@router.get("/{job_id}/results", response_model=ResultsResponse)
async def job_results(job_id: str, store=Depends(get_job_store)):
    return to_results(_load(store, job_id))


@router.post("/{job_id}/resume", response_model=JobCreated, status_code=202)
async def resume_job(
    job_id: str,
    background: BackgroundTasks,
    store=Depends(get_job_store),
    pipeline=Depends(get_pipeline),
):
    job = _load(store, job_id)
    if job.state in (JobState.PENDING, JobState.RUNNING):
        raise HTTPException(409, "Job is already running")
    if job.state == JobState.DONE and job.progress()["failed"] == 0:
        raise HTTPException(409, "Job is complete; nothing to resume")

    job.state = JobState.PENDING
    job.message = "Resuming"
    store.save(job)
    background.add_task(pipeline.run, job.job_id)
    return JobCreated(
        job_id=job.job_id,
        state=job.state.value,
        status_url=f"/jobs/{job.job_id}",
    )
