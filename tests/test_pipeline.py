"""Tests for EvaluationPipeline pause, resume, and error isolation (Day 11)."""

import asyncio
import sys
import tempfile
from pathlib import Path

backend_dir = Path(__file__).resolve().parent.parent / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.core.exceptions import AllProvidersFailedError
from app.schemas.pipeline import (
    Audit,
    Criterion,
    Decision,
    Evaluation,
    EvidenceChunk,
    JobState,
)
from app.services.agents.pipeline import EvaluationPipeline
from app.services.job_store import JobStore


class FakeCriteria:
    def extract(self, tender_id):
        return [
            Criterion(
                id=f"C{i}",
                category="eligibility",
                requirement=f"req {i}",
            )
            for i in range(1, 6)
        ]


class FakeRetriever:
    def retrieve(self, criterion, bidder_id):
        return [
            EvidenceChunk(
                chunk_id=f"ch-{criterion.id}",
                document_id=bidder_id,
                page=1,
                text="evidence",
            )
        ]


class EmptyRetriever:
    def retrieve(self, criterion, bidder_id):
        return []


class FlakyEvaluator:
    def __init__(self, fail_on_call=None):
        self.calls = 0
        self.fail_on_call = fail_on_call

    def evaluate(self, criterion, evidence):
        self.calls += 1
        if self.calls == self.fail_on_call:
            raise AllProvidersFailedError({"api": "429 quota"})
        return Evaluation(
            decision=Decision.PASS,
            reasoning="ok",
            evidence_refs=[evidence[0].chunk_id],
            provider="fake",
            model="fake-1",
        )


class FakeAuditor:
    def audit(self, criterion, evidence, evaluation):
        return Audit(
            agrees=True,
            findings="ok",
            provider="fake2",
            model="fake-2",
        )


def build(tmp_path, evaluator, retriever=None):
    store = JobStore(tmp_path)
    job = store.create("T1", "B1")
    pipe = EvaluationPipeline(
        store,
        FakeCriteria(),
        retriever or FakeRetriever(),
        evaluator,
        FakeAuditor(),
        concurrency=1,
    )
    return store, job, pipe


def test_pause_then_resume_does_not_repeat_work(tmp_path):
    ev = FlakyEvaluator(fail_on_call=3)
    store, job, pipe = build(tmp_path, ev)

    asyncio.run(pipe.run(job.job_id))
    j = store.get(job.job_id)
    assert j.state == JobState.PAUSED
    assert j.progress()["done"] == 2

    asyncio.run(pipe.run(job.job_id))
    j = store.get(job.job_id)
    assert j.state == JobState.DONE
    assert j.progress()["done"] == 5
    assert ev.calls == 6  # 5 real + 1 failed, nothing repeated


def test_no_evidence_is_unclear_and_skips_llm(tmp_path):
    ev = FlakyEvaluator()
    store, job, pipe = build(tmp_path, ev, retriever=EmptyRetriever())

    asyncio.run(pipe.run(job.job_id))
    j = store.get(job.job_id)
    assert j.state == JobState.DONE
    assert ev.calls == 0
    assert j.progress()["decisions"]["UNCLEAR"] == 5


def test_one_bad_criterion_does_not_kill_job(tmp_path):
    class Bad(FlakyEvaluator):
        def evaluate(self, criterion, evidence):
            if criterion.id == "C2":
                raise ValueError("malformed json")
            return super().evaluate(criterion, evidence)

    store, job, pipe = build(tmp_path, Bad())
    asyncio.run(pipe.run(job.job_id))
    j = store.get(job.job_id)
    assert j.state == JobState.DONE
    assert j.progress()["failed"] == 1
    assert j.progress()["done"] == 4


if __name__ == "__main__":
    for fn in (
        test_pause_then_resume_does_not_repeat_work,
        test_no_evidence_is_unclear_and_skips_llm,
        test_one_bad_criterion_does_not_kill_job,
    ):
        with tempfile.TemporaryDirectory() as td:
            fn(Path(td))
            print(f"PASS: {fn.__name__}")
