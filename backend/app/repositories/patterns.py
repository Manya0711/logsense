"""Queries for grouped error patterns."""

from __future__ import annotations

from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import ErrorCategory, ErrorPattern
from app.repositories.logs import completed_file_ids_subquery, count_rows, escape_like

PatternSort = Literal["count_desc", "last_seen_desc", "first_seen_asc"]

_ORDER = {
    "count_desc": (ErrorPattern.occurrence_count.desc(), ErrorPattern.id.asc()),
    "last_seen_desc": (ErrorPattern.last_seen.desc(), ErrorPattern.id.asc()),
    "first_seen_asc": (ErrorPattern.first_seen.asc(), ErrorPattern.id.asc()),
}


def _scoped(file_id: int | None):  # type: ignore[no-untyped-def]
    if file_id is not None:
        return ErrorPattern.log_file_id == file_id
    return ErrorPattern.log_file_id.in_(completed_file_ids_subquery())


def list_patterns(
    session: Session,
    file_id: int | None,
    category: ErrorCategory | None,
    search: str | None,
    sort: PatternSort,
    page: int,
    page_size: int,
) -> tuple[list[ErrorPattern], int]:
    stmt = select(ErrorPattern).where(_scoped(file_id))
    if category is not None:
        stmt = stmt.where(ErrorPattern.category == category)
    if search:
        stmt = stmt.where(ErrorPattern.template.ilike(f"%{escape_like(search)}%", escape="\\"))
    total = count_rows(session, stmt)
    rows = session.scalars(
        stmt.order_by(*_ORDER[sort]).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return list(rows), total


def category_summary(session: Session, file_id: int | None) -> list[tuple[ErrorCategory, int, int]]:
    """(category, distinct patterns, total occurrences), most occurrences first."""
    stmt = (
        select(
            ErrorPattern.category,
            func.count(ErrorPattern.id),
            func.coalesce(func.sum(ErrorPattern.occurrence_count), 0),
        )
        .where(_scoped(file_id))
        .group_by(ErrorPattern.category)
        .order_by(func.sum(ErrorPattern.occurrence_count).desc())
    )
    return [(cat, int(n), int(occ)) for cat, n, occ in session.execute(stmt).all()]
