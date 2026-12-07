"""File-backed atomic persistence for evaluation jobs (Day 11).

Uses one JSON file per job with atomic replacement so a crash mid-write
never leaves corrupt state. The method names mirror the Day 13 DB repository.
"""

import os
import threading
import uuid
from pathlib import Path
from typing import Optional

from app.schemas.pipeline import JobRecord, JobState, utcnow


class JobNotFoundError(Exception):
    """Raised when a job ID does not exist in the store."""


class JobStore:
    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _path(self, job_id: str) -> Path:
        return self.dir / f"{job_id}.json"

    def create(self, tender_id: str, bidder_id: str) -> JobRecord:
        job = JobRecord(
            job_id=uuid.uuid4().hex[:12],
            tender_id=tender_id,
            bidder_id=bidder_id,
        )
        self.save(job)
        return job

    def get(self, job_id: str) -> JobRecord:
        path = self._path(job_id)
        with self._lock:
            if not path.exists():
                raise JobNotFoundError(job_id)
            return JobRecord.model_validate_json(path.read_text(encoding="utf-8"))

    def save(self, job: JobRecord) -> None:
        job.updated_at = utcnow()
        path = self._path(job.job_id)
        tmp = path.with_suffix(".tmp")
        with self._lock:
            tmp.write_text(job.model_dump_json(indent=2), encoding="utf-8")
            os.replace(tmp, path)

    def list(self) -> list[JobRecord]:
        with self._lock:
            jobs = [
                JobRecord.model_validate_json(p.read_text(encoding="utf-8"))
                for p in self.dir.glob("*.json")
            ]
        return sorted(jobs, key=lambda j: j.created_at, reverse=True)

    def find_active(self, tender_id: str, bidder_id: str) -> Optional[JobRecord]:
        """Return an active (pending/running/paused) job for the same pair, if any."""
        active = {JobState.PENDING, JobState.RUNNING, JobState.PAUSED}
        for job in self.list():
            if (
                job.tender_id == tender_id
                and job.bidder_id == bidder_id
                and job.state in active
            ):
                return job
        return None

    def mark_orphans_paused(self) -> int:
        """Mark any job left RUNNING from a previous process as PAUSED."""
        count = 0
        for job in self.list():
            if job.state == JobState.RUNNING:
                job.state = JobState.PAUSED
                job.message = "Server restarted while running. Resume to continue."
                self.save(job)
                count += 1
        return count
