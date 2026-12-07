"""Agent orchestration pipeline with pause/resume and error isolation (Day 11)."""

import asyncio
import logging

from app.core.exceptions import AllProvidersFailedError
from app.schemas.pipeline import (
    Criterion,
    CriterionResult,
    CriterionStatus,
    Decision,
    Evaluation,
    JobRecord,
    JobState,
    utcnow,
)
from app.services.job_store import JobStore

log = logging.getLogger(__name__)

PAUSE_MESSAGE = (
    "Evaluation paused: provider quota reached or providers unavailable. "
    "Resume later."
)


class EvaluationPipeline:
    """Runs Agents A, B, C, and D per criterion with durable checkpoints."""

    def __init__(
        self,
        store: JobStore,
        criteria_agent,
        retriever,
        evaluator,
        auditor,
        concurrency: int = 3,
    ):
        self.store = store
        self.criteria_agent = criteria_agent
        self.retriever = retriever
        self.evaluator = evaluator
        self.auditor = auditor
        self.concurrency = concurrency
        self._running: set[str] = set()

    async def run(self, job_id: str) -> None:
        if job_id in self._running:
            log.warning("job %s already running, ignoring duplicate run", job_id)
            return
        self._running.add(job_id)
        try:
            await self._run(job_id)
        finally:
            self._running.discard(job_id)

    async def _run(self, job_id: str) -> None:
        job = self.store.get(job_id)
        job.state = JobState.RUNNING
        job.message = None
        self.store.save(job)
        log.info(
            "job %s started tender=%s bidder=%s",
            job_id,
            job.tender_id,
            job.bidder_id,
        )

        try:
            # Agent A runs once per job; extracted criteria are frozen inside the job.
            if not job.criteria:
                job.criteria = await asyncio.to_thread(
                    self.criteria_agent.extract, job.tender_id
                )
                if not job.criteria:
                    raise ValueError("Agent A returned no criteria for this tender")
                self.store.save(job)

            todo = [
                c
                for c in job.criteria
                if not (
                    job.results.get(c.id)
                    and job.results[c.id].status == CriterionStatus.DONE
                )
            ]

            pause = asyncio.Event()
            sem = asyncio.Semaphore(self.concurrency)
            await asyncio.gather(
                *(self._process(job, c, sem, pause) for c in todo)
            )
            self._finalize(job, pause)
        except AllProvidersFailedError as exc:
            log.warning("job %s paused during extraction: %s", job_id, exc)
            job.state = JobState.PAUSED
            job.message = PAUSE_MESSAGE
        except Exception as exc:
            log.exception("job %s failed", job_id)
            job.state = JobState.FAILED
            job.message = f"{type(exc).__name__}: {exc}"

        self.store.save(job)
        log.info(
            "job %s finished state=%s progress=%s",
            job_id,
            job.state.value,
            job.progress(),
        )

    def _finalize(self, job: JobRecord, pause: asyncio.Event) -> None:
        progress = job.progress()
        if pause.is_set():
            job.state = JobState.PAUSED
            job.message = PAUSE_MESSAGE
        elif progress["total"] > 0 and progress["failed"] == progress["total"]:
            job.state = JobState.FAILED
            job.message = "Every criterion failed. Check logs."
        else:
            job.state = JobState.DONE
            job.message = (
                f"{progress['failed']} criteria failed. Resume to retry them."
                if progress["failed"]
                else None
            )

    async def _process(
        self,
        job: JobRecord,
        criterion: Criterion,
        sem: asyncio.Semaphore,
        pause: asyncio.Event,
    ) -> None:
        async with sem:
            if pause.is_set():
                return

            result = job.results.get(criterion.id) or CriterionResult(
                criterion_id=criterion.id
            )
            result.attempts += 1
            result.error = None
            result.status = CriterionStatus.PENDING

            try:
                if result.evaluation is None:
                    # Agent B
                    result.evidence = await asyncio.to_thread(
                        self.retriever.retrieve, criterion, job.bidder_id
                    )
                    if not result.evidence:
                        result.evaluation = Evaluation(
                            decision=Decision.UNCLEAR,
                            reasoning=(
                                "No relevant evidence found in the bidder documents."
                            ),
                            provider="none",
                            model="none",
                            no_evidence=True,
                        )
                    else:
                        # Agent C
                        result.evaluation = await asyncio.to_thread(
                            self.evaluator.evaluate, criterion, result.evidence
                        )
                    job.results[criterion.id] = result
                    self.store.save(job)

                if result.audit is None and not result.evaluation.no_evidence:
                    # Agent D
                    result.audit = await asyncio.to_thread(
                        self.auditor.audit,
                        criterion,
                        result.evidence,
                        result.evaluation,
                    )

                result.status = CriterionStatus.DONE
                result.finished_at = utcnow()
            except AllProvidersFailedError as exc:
                log.warning(
                    "criterion %s: providers exhausted: %s", criterion.id, exc
                )
                pause.set()
                if result.evaluation is not None:
                    job.results[criterion.id] = result
                    self.store.save(job)
                return
            except Exception as exc:
                log.exception("criterion %s failed", criterion.id)
                result.status = CriterionStatus.FAILED
                result.error = f"{type(exc).__name__}: {exc}"
                result.finished_at = utcnow()

            job.results[criterion.id] = result
            self.store.save(job)
