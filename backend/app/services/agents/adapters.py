"""Thin adapters bridging Day 7-10 agent functions to the Day 11 pipeline."""

import httpx

from app.core.config import settings
from app.core.exceptions import AllProvidersFailedError
from app.schemas.audit import AuditVerdict
from app.schemas.evaluation import (
    EvaluationDecision,
    EvaluationResult as EvalResult,
    EvidenceChunk as EvalEvidenceChunk,
    EvidenceReference,
)
from app.schemas.pipeline import (
    Audit,
    Criterion,
    Decision,
    Evaluation,
    EvidenceChunk,
)
from app.services.agents.auditor import audit_evaluation
from app.services.agents.criteria_extractor import extract_criteria
from app.services.agents.evaluator import evaluate_criterion
from app.services.agents.evidence_retriever import retrieve_bidder_evidence
from app.services.llm import LLMError, get_llm


def _current_provider_and_model() -> tuple[str, str]:
    """Return the active LLM provider name and model identifier."""
    try:
        model = get_llm().model_name
    except Exception:
        model = settings.llm_model
    return settings.llm_provider, model


def _to_eval_criterion(criterion: Criterion) -> dict:
    return {
        "criterion_id": criterion.id,
        "category": criterion.category,
        "requirement": criterion.requirement,
        "mandatory": criterion.mandatory,
        "source_page": criterion.source_page,
    }


def _to_eval_evidence(evidence: list[EvidenceChunk]) -> list[EvalEvidenceChunk]:
    return [
        EvalEvidenceChunk(
            chunk_id=chunk.chunk_id,
            document_id=chunk.document_id,
            page=chunk.page,
            text=chunk.text,
            score=chunk.similarity,
        )
        for chunk in evidence
    ]


class CriteriaAdapter:
    """Adapter for Agent A (Criteria Extractor)."""

    def extract(self, tender_id: str) -> list[Criterion]:
        try:
            result = extract_criteria(tender_id)
        except (LLMError, httpx.HTTPError) as exc:
            raise AllProvidersFailedError({settings.llm_provider: str(exc)}) from exc

        return [
            Criterion(
                id=c.criterion_id or f"C{idx:03d}",
                category=(
                    c.category.value
                    if hasattr(c.category, "value")
                    else str(c.category)
                ),
                requirement=c.requirement,
                mandatory=c.mandatory,
                source_page=c.source_page,
            )
            for idx, c in enumerate(result.criteria, start=1)
        ]


class RetrieverAdapter:
    """Adapter for Agent B (Bidder Evidence Retriever)."""

    def retrieve(self, criterion: Criterion, bidder_id: str) -> list[EvidenceChunk]:
        hits = retrieve_bidder_evidence(
            criterion=_to_eval_criterion(criterion),
            bidder_document_id=bidder_id,
            top_k=3,
        )
        return [
            EvidenceChunk(
                chunk_id=h.chunk_id,
                document_id=h.document_id or bidder_id,
                page=h.page,
                text=h.text,
                similarity=h.score,
                ocr=False,
            )
            for h in hits
        ]


class EvaluatorAdapter:
    """Adapter for Agent C (Evaluator)."""

    def evaluate(
        self, criterion: Criterion, evidence: list[EvidenceChunk]
    ) -> Evaluation:
        try:
            res = evaluate_criterion(
                criterion=_to_eval_criterion(criterion),
                evidence=_to_eval_evidence(evidence),
            )
        except (LLMError, httpx.HTTPError) as exc:
            raise AllProvidersFailedError({settings.llm_provider: str(exc)}) from exc

        if not res.is_supported and "LLM response format error" in res.reasoning:
            raise ValueError(res.reasoning)

        provider, model = _current_provider_and_model()
        return Evaluation(
            decision=Decision(res.decision.value),
            reasoning=res.reasoning,
            evidence_refs=[
                ref.chunk_id for ref in res.evidence_references if ref.chunk_id
            ],
            provider=provider,
            model=model,
            no_evidence=not evidence,
        )


class AuditorAdapter:
    """Adapter for Agent D (Auditor)."""

    def audit(
        self,
        criterion: Criterion,
        evidence: list[EvidenceChunk],
        evaluation: Evaluation,
    ) -> Audit:
        raw_evidence = _to_eval_evidence(evidence)
        eval_result = EvalResult(
            criterion_id=criterion.id,
            category=criterion.category,
            requirement=criterion.requirement,
            decision=EvaluationDecision(evaluation.decision.value),
            reasoning=evaluation.reasoning,
            evidence_references=[
                EvidenceReference(chunk_id=cid) for cid in evaluation.evidence_refs
            ],
            raw_evidence=raw_evidence,
        )

        try:
            record = audit_evaluation(eval_result, raw_evidence=raw_evidence)
        except (LLMError, httpx.HTTPError) as exc:
            raise AllProvidersFailedError({settings.llm_provider: str(exc)}) from exc

        provider, model = _current_provider_and_model()
        agrees = (
            record.auditor_verdict == AuditVerdict.CONFIRMED
            and record.recommended_decision.value == evaluation.decision.value
        )
        needs_review = (
            record.requires_human_intervention
            or record.auditor_verdict != AuditVerdict.CONFIRMED
        )

        return Audit(
            agrees=agrees,
            findings=record.auditor_reasoning,
            needs_human_review=needs_review,
            provider=provider,
            model=model,
        )
