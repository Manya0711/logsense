"""Anomaly presentation and explanation orchestration."""

from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.models import AnomalyReport, ExplanationSource
from app.repositories.anomalies import related_events
from app.schemas.anomalies import (
    AnomalyDetail,
    AnomalyListItem,
    DetectionReasonOut,
    Explanation,
    ExplanationOut,
    PossibleCause,
    RelatedContext,
)
from app.schemas.logs import LogEntryOut
from app.services.explanation import (
    RULE_ENGINE_VERSION,
    ExplanationContext,
    build_rule_based_explanation,
    observed_facts,
)
from app.llm.prompt import build_prompt
from app.llm.providers import LLMError, LLMProvider
from app.llm.validation import parse_and_validate

logger = logging.getLogger(__name__)

LLM_DISCLAIMER = (
    "AI-generated from redacted log evidence: possible causes are unverified hypotheses, "
    "and no action has been taken automatically."
)


def to_list_item(report: AnomalyReport) -> AnomalyListItem:
    entry = report.log_entry
    reasons = report.detection_reasons or []
    return AnomalyListItem(
        id=report.id,
        log_entry_id=entry.id,
        log_file_id=report.log_file_id,
        timestamp=entry.timestamp,
        level=entry.level,
        service=entry.service,
        message=entry.message,
        error_category=entry.error_category,
        anomaly_score=report.anomaly_score,
        score_percentile=report.score_percentile,
        status=report.status,
        potential_impact=report.potential_impact,
        top_reason=reasons[0].get("description") if reasons else None,
        has_explanation=report.explanation is not None,
    )


def _cached_explanation(report: AnomalyReport) -> ExplanationOut | None:
    if report.explanation is None or report.explanation_source is None or report.explained_at is None:
        return None
    return ExplanationOut(
        anomaly_id=report.id,
        source=report.explanation_source,
        model=report.explanation_model,
        generated_at=report.explained_at,
        cached=True,
        explanation=Explanation.model_validate(report.explanation),
    )


def build_detail(session: Session, report: AnomalyReport, window_minutes: int) -> AnomalyDetail:
    entry = report.log_entry
    related = related_events(session, entry, window_minutes)
    return AnomalyDetail(
        id=report.id,
        status=report.status,
        anomaly_score=report.anomaly_score,
        score_percentile=report.score_percentile,
        threshold=report.threshold,
        detection_reasons=[DetectionReasonOut.model_validate(r) for r in report.detection_reasons or []],
        potential_impact=report.potential_impact,
        created_at=report.created_at,
        entry=LogEntryOut.model_validate(entry),
        raw_line=entry.raw_line,
        template=entry.template,
        file_name=report.log_file.original_filename,
        related=RelatedContext(
            window_minutes=window_minutes,
            same_service_events=[LogEntryOut.model_validate(e) for e in related.same_service_events],
            same_template_count=related.same_template_count,
            same_service_error_count=related.same_service_error_count,
        ),
        explanation=_cached_explanation(report),
    )


def _llm_explanation(ctx: ExplanationContext, provider: LLMProvider) -> tuple[Explanation, str]:
    """Ask the LLM for the interpretive fields; facts always come from the database."""
    payload = build_prompt(ctx)
    result = provider.generate(payload)
    draft = parse_and_validate(result.text, payload.evidence_text)
    explanation = Explanation(
        observed_facts=observed_facts(ctx),
        what_happened=draft.what_happened,
        why_unusual=draft.why_unusual,
        possible_causes=[PossibleCause(cause=c.cause, rationale=c.rationale) for c in draft.possible_causes],
        potential_impact=draft.potential_impact,
        troubleshooting_steps=draft.troubleshooting_steps,
        limitations=f"{draft.limitations} {LLM_DISCLAIMER}",
    )
    return explanation, result.model


def explain_anomaly(
    session: Session,
    report: AnomalyReport,
    provider: LLMProvider | None,
    force_refresh: bool = False,
    window_minutes: int = 5,
) -> ExplanationOut:
    """Return the cached explanation, or generate and store a new one.

    The LLM is tried first when configured; any failure (unreachable, refusal,
    invalid or ungrounded output) falls back to the rule-based engine, and the
    reason is returned as `notice`. Fallback results are not cached when the LLM
    is configured, so a later request can try the LLM again.
    """
    if not force_refresh:
        cached = _cached_explanation(report)
        if cached is not None and not (provider is not None and cached.source == ExplanationSource.RULE_BASED):
            return cached

    ctx = ExplanationContext(
        report=report,
        related=related_events(session, report.log_entry, window_minutes),
        window_minutes=window_minutes,
    )
    notice: str | None = None
    if provider is not None:
        try:
            explanation, model = _llm_explanation(ctx, provider)
            source = ExplanationSource.LLM
        except LLMError as exc:
            # Log the reason only: prompts and log content stay out of the server logs.
            logger.warning("LLM explanation for anomaly %s failed (%s): %s", report.id, type(exc).__name__, exc)
            notice = f"AI explanation unavailable: {exc}. Showing the rule-based explanation."
    if notice is not None or provider is None:
        explanation = build_rule_based_explanation(ctx)
        source, model = ExplanationSource.RULE_BASED, RULE_ENGINE_VERSION

    report.explanation = explanation.model_dump(mode="json")
    report.explanation_source = source
    report.explanation_model = model
    report.explained_at = utcnow()
    session.commit()

    return ExplanationOut(
        anomaly_id=report.id,
        source=source,
        model=model,
        generated_at=report.explained_at,
        cached=False,
        explanation=explanation,
        notice=notice,
    )
