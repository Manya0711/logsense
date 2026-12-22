"""Queries for users, log files and log entries."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError
from app.models import FileStatus, LogEntry, LogFile, LogLevel, User

EntrySort = Literal["time_asc", "time_desc", "score_desc", "line_asc"]


def escape_like(term: str) -> str:
    """Escape LIKE wildcards so user search text is matched literally."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def count_rows(session: Session, stmt: Select) -> int:  # type: ignore[type-arg]
    return session.scalar(select(func.count()).select_from(stmt.order_by(None).subquery())) or 0


# --------------------------------------------------------------------------- #
# Users
# --------------------------------------------------------------------------- #
def get_or_create_user(session: Session, email: str) -> User:
    user = session.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, full_name="Demo User")
        session.add(user)
        session.flush()
    return user


# --------------------------------------------------------------------------- #
# Log files
# --------------------------------------------------------------------------- #
def get_log_file(session: Session, file_id: int) -> LogFile:
    log_file = session.get(LogFile, file_id)
    if log_file is None:
        raise NotFoundError(f"Log file {file_id} not found.")
    return log_file


def list_log_files(
    session: Session, page: int, page_size: int, status: FileStatus | None = None
) -> tuple[list[LogFile], int]:
    stmt = select(LogFile)
    if status is not None:
        stmt = stmt.where(LogFile.status == status)
    total = count_rows(session, stmt)
    rows = session.scalars(
        stmt.order_by(LogFile.uploaded_at.desc(), LogFile.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(rows), total


def completed_file_ids_subquery() -> Select:  # type: ignore[type-arg]
    """Only fully processed files contribute to analytics."""
    return select(LogFile.id).where(LogFile.status == FileStatus.COMPLETED)


# --------------------------------------------------------------------------- #
# Log entries
# --------------------------------------------------------------------------- #
@dataclass(slots=True)
class EntryFilters:
    file_id: int | None = None
    levels: list[LogLevel] = field(default_factory=list)
    services: list[str] = field(default_factory=list)
    search: str | None = None
    start: datetime | None = None
    end: datetime | None = None
    is_anomaly: bool | None = None


def apply_entry_filters(stmt: Select, filters: EntryFilters) -> Select:  # type: ignore[type-arg]
    if filters.file_id is not None:
        stmt = stmt.where(LogEntry.log_file_id == filters.file_id)
    else:
        stmt = stmt.where(LogEntry.log_file_id.in_(completed_file_ids_subquery()))
    if filters.levels:
        stmt = stmt.where(LogEntry.level.in_(filters.levels))
    if filters.services:
        stmt = stmt.where(LogEntry.service.in_(filters.services))
    if filters.search:
        stmt = stmt.where(LogEntry.message.ilike(f"%{escape_like(filters.search)}%", escape="\\"))
    if filters.start is not None:
        stmt = stmt.where(LogEntry.timestamp >= filters.start)
    if filters.end is not None:
        stmt = stmt.where(LogEntry.timestamp <= filters.end)
    if filters.is_anomaly is not None:
        stmt = stmt.where(LogEntry.is_anomaly.is_(filters.is_anomaly))
    return stmt


_ENTRY_ORDER = {
    "time_asc": (LogEntry.timestamp.asc(), LogEntry.id.asc()),
    "time_desc": (LogEntry.timestamp.desc(), LogEntry.id.desc()),
    "score_desc": (LogEntry.anomaly_score.desc(), LogEntry.id.asc()),
    "line_asc": (LogEntry.log_file_id.asc(), LogEntry.line_number.asc()),
}


def list_entries(
    session: Session, filters: EntryFilters, sort: EntrySort, page: int, page_size: int
) -> tuple[list[LogEntry], int]:
    stmt = apply_entry_filters(select(LogEntry), filters)
    total = count_rows(session, stmt)
    rows = session.scalars(
        stmt.order_by(*_ENTRY_ORDER[sort]).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(rows), total


def list_services(session: Session, file_id: int | None = None) -> list[str]:
    stmt = apply_entry_filters(select(LogEntry.service).distinct(), EntryFilters(file_id=file_id))
    return sorted(session.scalars(stmt).all())
