from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter

from app.api.deps import DbSession
from app.core.errors import ValidationFailed
from app.repositories.logs import get_log_file
from app.schemas.common import ERROR_RESPONSES
from app.schemas.dashboard import Bucket, DashboardSummary
from app.services.dashboard import build_summary

router = APIRouter(prefix="/dashboard", tags=["Dashboard"], responses=ERROR_RESPONSES)


@router.get("/summary", response_model=DashboardSummary, summary="KPIs and chart data")
def dashboard_summary(
    session: DbSession,
    file_id: int | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    bucket: Bucket | None = None,
) -> DashboardSummary:
    """All values are aggregated from processed log entries. Omit `file_id` for all files.

    `bucket` is chosen automatically from the time span when omitted.
    """
    if start and end and start > end:
        raise ValidationFailed("`start` must be before `end`.")
    if file_id is not None:
        get_log_file(session, file_id)
    return build_summary(session, file_id, start, end, bucket)
