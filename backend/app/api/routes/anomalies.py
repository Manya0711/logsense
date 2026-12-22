from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession, LLMProviderDep, PageParams
from app.models import AnomalyStatus, ErrorCategory, LogLevel
from app.repositories import anomalies as repo
from app.repositories.logs import get_log_file
from app.schemas.anomalies import (
    AnomalyDetail,
    AnomalyListItem,
    AnomalySort,
    AnomalyStatusUpdate,
    ExplanationOut,
)
from app.schemas.common import ERROR_RESPONSES, Page
from app.services import anomalies as service

router = APIRouter(prefix="/anomalies", tags=["Anomalies"], responses=ERROR_RESPONSES)


@router.get("", response_model=Page[AnomalyListItem], summary="Search, filter and rank anomalies")
def list_anomalies(
    session: DbSession,
    pages: PageParams,
    file_id: int | None = None,
    level: Annotated[list[LogLevel], Query()] = [],  # noqa: B006
    service_name: Annotated[list[str], Query(alias="service")] = [],  # noqa: B006
    category: Annotated[list[ErrorCategory], Query()] = [],  # noqa: B006
    status: AnomalyStatus | None = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    min_score: float | None = None,
    sort: AnomalySort = "score_desc",
) -> Page[AnomalyListItem]:
    if file_id is not None:
        get_log_file(session, file_id)
    filters = repo.AnomalyFilters(
        file_id=file_id, levels=level, services=service_name, categories=category,
        status=status, search=search or None, min_score=min_score,
    )
    reports, total = repo.list_anomalies(session, filters, sort, pages.page, pages.page_size)
    return Page.build([service.to_list_item(r) for r in reports], total, pages.page, pages.page_size)


@router.get("/{anomaly_id}", response_model=AnomalyDetail, summary="Anomaly with context and reasons")
def get_anomaly(
    anomaly_id: int,
    session: DbSession,
    context_minutes: Annotated[int, Query(ge=1, le=240)] = 5,
) -> AnomalyDetail:
    report = repo.get_anomaly(session, anomaly_id)
    return service.build_detail(session, report, context_minutes)


@router.patch("/{anomaly_id}", response_model=AnomalyDetail, summary="Update triage status")
def update_anomaly(anomaly_id: int, body: AnomalyStatusUpdate, session: DbSession) -> AnomalyDetail:
    report = repo.get_anomaly(session, anomaly_id)
    report.status = body.status
    session.commit()
    return service.build_detail(session, report, 5)


@router.post(
    "/{anomaly_id}/explain",
    response_model=ExplanationOut,
    summary="Generate (or return cached) explanation",
)
def explain_anomaly(
    anomaly_id: int,
    session: DbSession,
    provider: LLMProviderDep,
    force_refresh: bool = False,
) -> ExplanationOut:
    """Explain an anomaly with the configured LLM, or the rule-based engine as fallback.

    Observed facts are always computed from the database; the LLM only writes the
    interpretation, from redacted evidence, and its output is validated before use.
    If the LLM is unavailable or its output fails validation, the rule-based
    explanation is returned and `notice` says why. Suggested steps are never executed.
    """
    report = repo.get_anomaly(session, anomaly_id)
    return service.explain_anomaly(session, report, provider, force_refresh=force_refresh)
