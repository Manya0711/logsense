from __future__ import annotations

from fastapi import APIRouter, Response

from app.api.deps import DbSession
from app.db.base import utcnow
from app.repositories.logs import get_log_file
from app.schemas.common import ERROR_RESPONSES
from app.services.reports import ReportFormat, ReportType, build_csv, build_pdf

router = APIRouter(prefix="/reports", tags=["Reports"], responses=ERROR_RESPONSES)

_MEDIA = {"csv": "text/csv; charset=utf-8", "pdf": "application/pdf"}


@router.get(
    "/export",
    summary="Download an anomaly, error or summary report",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}, "application/pdf": {}}}},
)
def export_report(
    session: DbSession,
    type: ReportType = "anomalies",  # noqa: A002 - public query parameter name
    format: ReportFormat = "csv",  # noqa: A002
    file_id: int | None = None,
) -> Response:
    if file_id is not None:
        get_log_file(session, file_id)
    content = build_csv(session, type, file_id) if format == "csv" else build_pdf(session, type, file_id)
    scope = f"file{file_id}" if file_id else "all"
    filename = f"logsense_{type}_{scope}_{utcnow():%Y%m%d_%H%M%S}.{format}"
    return Response(
        content=content,
        media_type=_MEDIA[format],
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
