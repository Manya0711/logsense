from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DbSession, PageParams
from app.models import ErrorCategory
from app.repositories import patterns as repo
from app.repositories.logs import get_log_file
from app.schemas.common import ERROR_RESPONSES, Page
from app.schemas.patterns import CategorySummary, ErrorPatternOut

router = APIRouter(prefix="/errors", tags=["Error Patterns"], responses=ERROR_RESPONSES)


@router.get("/patterns", response_model=Page[ErrorPatternOut], summary="Grouped recurring errors")
def list_patterns(
    session: DbSession,
    pages: PageParams,
    file_id: int | None = None,
    category: ErrorCategory | None = None,
    search: Annotated[str | None, Query(max_length=200)] = None,
    sort: repo.PatternSort = "count_desc",
) -> Page[ErrorPatternOut]:
    if file_id is not None:
        get_log_file(session, file_id)
    rows, total = repo.list_patterns(
        session, file_id, category, search or None, sort, pages.page, pages.page_size
    )
    return Page.build([ErrorPatternOut.model_validate(r) for r in rows], total, pages.page, pages.page_size)


@router.get("/categories", response_model=list[CategorySummary], summary="Totals per error category")
def category_totals(session: DbSession, file_id: int | None = None) -> list[CategorySummary]:
    if file_id is not None:
        get_log_file(session, file_id)
    return [
        CategorySummary(category=c, patterns=n, occurrences=o)
        for c, n, o in repo.category_summary(session, file_id)
    ]
