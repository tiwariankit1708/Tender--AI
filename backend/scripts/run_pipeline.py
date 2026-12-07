"""Run one real end-to-end evaluation job from the terminal (Day 11).

Usage (from backend/):
    python -m scripts.run_pipeline <tender_id> <bidder_id>
"""

import asyncio
import sys

from app.core.config import settings
from app.services.agents.adapters import (
    AuditorAdapter,
    CriteriaAdapter,
    EvaluatorAdapter,
    RetrieverAdapter,
)
from app.services.agents.pipeline import EvaluationPipeline
from app.services.job_store import JobStore


async def main(tender_id: str, bidder_id: str) -> None:
    store = JobStore(settings.resolved_job_dir)
    pipe = EvaluationPipeline(
        store,
        CriteriaAdapter(),
        RetrieverAdapter(),
        EvaluatorAdapter(),
        AuditorAdapter(),
        concurrency=settings.pipeline_concurrency,
    )
    job = store.create(tender_id, bidder_id)
    await pipe.run(job.job_id)
    job = store.get(job.job_id)
    print(job.state.value, job.progress(), job.message)
    print(f"Job file: {settings.resolved_job_dir / f'{job.job_id}.json'}")


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python -m scripts.run_pipeline <tender_id> <bidder_id>")
        sys.exit(1)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
