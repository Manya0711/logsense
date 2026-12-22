"""Queries for anomaly reports and their surrounding context."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.errors import NotFoundError
from app.models import AnomalyReport, AnomalyStatus, ErrorCategory, LogEntry, LogLevel
from app.repositories.logs import completed_file_ids_subquery, count_rows, escape_like
from app.schemas.anomalies import AnomalySort


@dataclass(slots=True)
class AnomalyFilters:
    file_id: int | None = None
    levels: list[LogLevel] = field(default_factory=list)
    services: list[str] = field(default_factory=list)
    categories: list[ErrorCategory] = field(default_factory=list)
    status: AnomalyStatus | None = None
    search: str | None = None
    min_score: float | None = None


_ORDER = {
    "score_desc": (AnomalyReport.anomaly_score.desc(), AnomalyReport.id.asc()),
    "score_asc": (AnomalyReport.anomaly_score.asc(), AnomalyReport.id.asc()),
    "time_desc": (LogEntry.timestamp.desc(), AnomalyReport.id.desc()),
    "time_asc": (LogEntry.timestamp.asc(), AnomalyReport.id.asc()),
}


def list_anomalies(
    session: Session, filters: AnomalyFilters, sort: AnomalySort, page: int, page_size: int
) -> tuple[list[AnomalyReport], int]:
    stmt = select(AnomalyReport).join(AnomalyReport.log_entry)
    if filters.file_id is not None:
        stmt = stmt.where(AnomalyReport.log_file_id == filters.file_id)
    else:
        stmt = stmt.where(AnomalyReport.log_file_id.in_(completed_file_ids_subquery()))
    if filters.levels:
        stmt = stmt.where(LogEntry.level.in_(filters.levels))
    if filters.services:
        stmt = stmt.where(LogEntry.service.in_(filters.services))
    if filters.categories:
        stmt = stmt.where(LogEntry.error_category.in_(filters.categories))
    if filters.status is not None:
        stmt = stmt.where(AnomalyReport.status == filters.status)
    if filters.search:
        stmt = stmt.where(LogEntry.message.ilike(f"%{escape_like(filters.search)}%", escape="\\"))
    if filters.min_score is not None:
        stmt = stmt.where(AnomalyReport.anomaly_score >= filters.min_score)

    total = count_rows(session, stmt)
    rows = session.scalars(
        stmt.options(joinedload(AnomalyReport.log_entry))
        .order_by(*_ORDER[sort])
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def get_anomaly(session: Session, anomaly_id: int) -> AnomalyReport:
    report = session.scalar(
        select(AnomalyReport)
        .options(joinedload(AnomalyReport.log_entry), joinedload(AnomalyReport.log_file))
        .where(AnomalyReport.id == anomaly_id)
    )
    if report is None:
        raise NotFoundError(f"Anomaly {anomaly_id} not found.")
    return report


@dataclass(slots=True)
class RelatedEvents:
    same_service_events: list[LogEntry]
    same_template_count: int
    same_service_error_count: int


def related_events(
    session: Session, entry: LogEntry, window_minutes: int, limit: int = 50
) -> RelatedEvents:
    """Events near the anomaly: same file + service within +/- window, nearest first."""
    same_template = session.scalar(
        select(func.count()).where(
            LogEntry.log_file_id == entry.log_file_id,
            LogEntry.template_hash == entry.template_hash,
        )
    ) or 0

    if entry.timestamp is None:
        # No time information: fall back to neighbouring lines in the file.
        stmt = select(LogEntry).where(
            LogEntry.log_file_id == entry.log_file_id,
            LogEntry.service == entry.service,
            LogEntry.line_number.between(entry.line_number - 200, entry.line_number + 200),
            LogEntry.id != entry.id,
        ).order_by(LogEntry.line_number)
    else:
        window = timedelta(minutes=window_minutes)
        stmt = select(LogEntry).where(
            LogEntry.log_file_id == entry.log_file_id,
            LogEntry.service == entry.service,
            LogEntry.timestamp.between(entry.timestamp - window, entry.timestamp + window),
            LogEntry.id != entry.id,
        ).order_by(LogEntry.timestamp, LogEntry.line_number)

    errors = session.scalar(
        select(func.count()).select_from(
            stmt.where(LogEntry.level.in_([LogLevel.ERROR, LogLevel.CRITICAL])).order_by(None).subquery()
        )
    ) or 0
    events = list(session.scalars(stmt.limit(limit)).all())
    return RelatedEvents(
        same_service_events=events,
        same_template_count=int(same_template),
        same_service_error_count=int(errors),
    )
