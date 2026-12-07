"""Shared FastAPI dependencies for JobStore and EvaluationPipeline."""

from functools import lru_cache

from app.core.config import settings
from app.services.agents.adapters import (
    AuditorAdapter,
    CriteriaAdapter,
    EvaluatorAdapter,
    RetrieverAdapter,
)
from app.services.agents.pipeline import EvaluationPipeline
from app.services.job_store import JobStore


@lru_cache
def get_job_store() -> JobStore:
    return JobStore(settings.resolved_job_dir)


@lru_cache
def get_pipeline() -> EvaluationPipeline:
    return EvaluationPipeline(
        store=get_job_store(),
        criteria_agent=CriteriaAdapter(),
        retriever=RetrieverAdapter(),
        evaluator=EvaluatorAdapter(),
        auditor=AuditorAdapter(),
        concurrency=settings.pipeline_concurrency,
    )
