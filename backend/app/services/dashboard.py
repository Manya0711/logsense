"""Dashboard aggregates, computed with SQL over stored entries (nothing hard-coded)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import Integer, case, func, literal_column, select
from sqlalchemy.orm import Session
from sqlalchemy.sql.elements import ColumnElement

from app.models import FileStatus, LogEntry, LogFile, LogLevel
from app.repositories.logs import EntryFilters, apply_entry_filters
from app.schemas.dashboard import (
    KPIs,
    Bucket,
    DashboardSummary,
    LevelCount,
    ServiceStat,
    TimeBucket,
    TopError,
)

_ERROR_LEVELS = (LogLevel.ERROR, LogLevel.CRITICAL)
_SQLITE_FORMATS = {
    "minute": "%Y-%m-%d %H:%M:00",
    "hour": "%Y-%m-%d %H:00:00",
    "day": "%Y-%m-%d 00:00:00",
}
_MAX_MINUTE_SPAN = timedelta(days=2)


def _flag(condition: ColumnElement[bool]) -> ColumnElement[int]:
    return func.coalesce(func.sum(case((condition, 1), else_=0)), 0).cast(Integer)


def choose_bucket(start: datetime | None, end: datetime | None, requested: Bucket | None) -> Bucket:
    """Auto-select a granularity that yields a readable number of points."""
    if start is None or end is None:
        return requested or "hour"
    span = end - start
    if requested == "minute" and span > _MAX_MINUTE_SPAN:
        return "hour"  # avoid returning tens of thousands of points
    if requested:
        return requested
    if span <= timedelta(hours=3):
        return "minute"
    if span <= timedelta(days=3):
        return "hour"
    return "day"


def _bucket_expr(session: Session, bucket: Bucket) -> ColumnElement[object]:
    if session.get_bind().dialect.name == "postgresql":
        # Truncate in UTC regardless of the server's TimeZone setting. Literals (not
        # bind params) so SELECT and GROUP BY render identical expressions; `bucket`
        # is a validated Literal, never user text.
        return func.date_trunc(
            literal_column(f"'{bucket}'"), func.timezone(literal_column("'UTC'"), LogEntry.timestamp)
        )
    return func.strftime(_SQLITE_FORMATS[bucket], LogEntry.timestamp)


def _as_utc(value: object) -> datetime:
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    assert isinstance(dt, datetime)
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def build_summary(
    session: Session,
    file_id: int | None,
    start: datetime | None,
    end: datetime | None,
    bucket: Bucket | None,
) -> DashboardSummary:
    filters = EntryFilters(file_id=file_id, start=start, end=end)

    kpi_row = session.execute(
        apply_entry_filters(
            select(
                func.count(LogEntry.id),
                _flag(LogEntry.is_anomaly.is_(True)),
                _flag(LogEntry.level == LogLevel.ERROR),
                _flag(LogEntry.level == LogLevel.CRITICAL),
                _flag(LogEntry.level == LogLevel.WARNING),
                func.min(LogEntry.timestamp),
                func.max(LogEntry.timestamp),
            ),
            filters,
        )
    ).one()
    total, anomalies, errors, critical, warnings, t_min, t_max = kpi_row
    total = int(total or 0)
    anomalies = int(anomalies or 0)

    files_stmt = select(func.count(LogFile.id)).where(LogFile.status == FileStatus.COMPLETED)
    if file_id is not None:
        files_stmt = files_stmt.where(LogFile.id == file_id)
    files_processed = int(session.scalar(files_stmt) or 0)

    range_start = _as_utc(t_min) if t_min is not None else None
    range_end = _as_utc(t_max) if t_max is not None else None
    chosen = choose_bucket(range_start, range_end, bucket)

    bucket_col = _bucket_expr(session, chosen).label("bucket")
    volume_rows = session.execute(
        apply_entry_filters(
            select(
                bucket_col,
                func.count(LogEntry.id),
                _flag(LogEntry.is_anomaly.is_(True)),
                _flag(LogEntry.level.in_(_ERROR_LEVELS)),
            ).where(LogEntry.timestamp.is_not(None)),
            filters,
        )
        .group_by(bucket_col)
        .order_by(bucket_col)
    ).all()

    severity_rows = session.execute(
        apply_entry_filters(select(LogEntry.level, func.count(LogEntry.id)), filters)
        .group_by(LogEntry.level)
        .order_by(func.count(LogEntry.id).desc())
    ).all()

    anomalies_col = _flag(LogEntry.is_anomaly.is_(True))
    service_rows = session.execute(
        apply_entry_filters(
            select(
                LogEntry.service,
                func.count(LogEntry.id),
                anomalies_col,
                _flag(LogEntry.level.in_(_ERROR_LEVELS)),
            ),
            filters,
        )
        .group_by(LogEntry.service)
        .order_by(anomalies_col.desc(), func.count(LogEntry.id).desc())
        .limit(15)
    ).all()

    # Computed from entries (not the per-file pattern table) so the time filter applies.
    top_error_rows = session.execute(
        apply_entry_filters(
            select(
                LogEntry.error_category,
                LogEntry.template,
                func.min(LogEntry.message),
                func.count(LogEntry.id),
                func.max(LogEntry.timestamp),
            ).where(LogEntry.error_category.is_not(None)),
            filters,
        )
        .group_by(LogEntry.error_category, LogEntry.template)
        .order_by(func.count(LogEntry.id).desc())
        .limit(10)
    ).all()

    version_stmt = select(LogFile.model_version).where(LogFile.status == FileStatus.COMPLETED)
    if file_id is not None:
        version_stmt = version_stmt.where(LogFile.id == file_id)
    model_version = session.scalar(version_stmt.order_by(LogFile.processed_at.desc()).limit(1))

    return DashboardSummary(
        kpis=KPIs(
            files_processed=files_processed,
            total_logs=total,
            normal_events=total - anomalies,
            anomalies=anomalies,
            error_count=int(errors or 0),
            critical_count=int(critical or 0),
            warning_count=int(warnings or 0),
            anomaly_percentage=round(anomalies / total * 100, 2) if total else 0.0,
        ),
        time_range_start=range_start,
        time_range_end=range_end,
        bucket=chosen,
        volume_over_time=[
            TimeBucket(bucket=_as_utc(b), total=int(t), anomalies=int(a), errors=int(e))
            for b, t, a, e in volume_rows
            if b is not None
        ],
        severity_distribution=[LevelCount(level=str(lvl.value), count=int(c)) for lvl, c in severity_rows],
        service_distribution=[
            ServiceStat(service=s, total=int(t), anomalies=int(a), errors=int(e))
            for s, t, a, e in service_rows
        ],
        top_errors=[
            TopError(
                category=cat.value,
                template=tpl,
                sample_message=sample[:500],
                count=int(n),
                last_seen=_as_utc(last) if last is not None else None,
            )
            for cat, tpl, sample, n, last in top_error_rows
        ],
        model_version=model_version,
    )
