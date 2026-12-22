"""Log upload, file management and log entry exploration."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile, status
from logsense_ml.scoring import Scorer
from sqlalchemy.orm import Session, sessionmaker
from starlette.concurrency import run_in_threadpool

from app.api.deps import DbSession, PageParams, SettingsDep, get_scorer, get_session_factory
from app.core.errors import ConflictError, NotFoundError, ValidationFailed
from app.models import FileStatus, LogEntry, LogFile, LogLevel
from app.repositories import logs as repo
from app.schemas.common import ERROR_RESPONSES, Page
from app.schemas.logs import LogEntryDetail, LogEntryOut, LogFileOut
from app.services.ingestion import StoredUpload, process_log_file, save_upload

router = APIRouter(prefix="/logs", tags=["Logs"], responses=ERROR_RESPONSES)


def _register_upload(factory: sessionmaker[Session], stored: StoredUpload, email: str) -> LogFile:
    with factory() as session:
        user = repo.get_or_create_user(session, email)
        log_file = LogFile(
            user_id=user.id,
            original_filename=stored.original_filename,
            stored_path=str(stored.stored_path),
            file_format=stored.file_format,
            size_bytes=stored.size_bytes,
            status=FileStatus.PENDING,
        )
        session.add(log_file)
        session.commit()
        session.refresh(log_file)
        return log_file


@router.post(
    "/upload",
    response_model=LogFileOut,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Upload a .log, .txt or .csv file for analysis",
    responses={413: ERROR_RESPONSES[422] | {"description": "File too large"},
               415: ERROR_RESPONSES[422] | {"description": "Unsupported file type"}},
)
async def upload_log(
    background: BackgroundTasks,
    settings: SettingsDep,
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
    scorer: Annotated[Scorer, Depends(get_scorer)],
    file: Annotated[UploadFile, File(description="Log file (.log, .txt, .csv)")],
) -> LogFile:
    """Validates and stores the file, then processes it in the background.

    Poll `GET /api/logs/files/{id}` until `status` is `completed` or `failed`.
    """
    stored = await save_upload(file, settings)
    log_file = await run_in_threadpool(_register_upload, factory, stored, settings.default_user_email)
    background.add_task(process_log_file, log_file.id, factory, scorer)
    return log_file


@router.get("/files", response_model=Page[LogFileOut], summary="List uploaded files")
def list_files(
    session: DbSession,
    pages: PageParams,
    status_filter: Annotated[FileStatus | None, Query(alias="status")] = None,
) -> Page[LogFileOut]:
    files, total = repo.list_log_files(session, pages.page, pages.page_size, status_filter)
    return Page.build([LogFileOut.model_validate(f) for f in files], total, pages.page, pages.page_size)


@router.get("/files/{file_id}", response_model=LogFileOut, summary="Get a file and its processing status")
def get_file(file_id: int, session: DbSession) -> LogFile:
    return repo.get_log_file(session, file_id)


@router.delete("/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a file and its data")
def delete_file(file_id: int, session: DbSession) -> Response:
    log_file = repo.get_log_file(session, file_id)
    if log_file.status == FileStatus.PROCESSING:
        raise ConflictError("File is still being processed; try again when it finishes.")
    stored_path = Path(log_file.stored_path)
    session.delete(log_file)
    session.commit()
    stored_path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/entries", response_model=Page[LogEntryOut], summary="Search and filter log entries")
def list_entries(
    session: DbSession,
    pages: PageParams,
    file_id: int | None = None,
    level: Annotated[list[LogLevel], Query(description="Repeatable, e.g. level=ERROR&level=CRITICAL")] = [],  # noqa: B006
    service: Annotated[list[str], Query(description="Repeatable service filter")] = [],  # noqa: B006
    search: Annotated[str | None, Query(max_length=200, description="Case-insensitive message search")] = None,
    start: datetime | None = None,
    end: datetime | None = None,
    is_anomaly: bool | None = None,
    sort: Annotated[repo.EntrySort, Query()] = "time_asc",
) -> Page[LogEntryOut]:
    if start and end and start > end:
        raise ValidationFailed("`start` must be before `end`.")
    if file_id is not None:
        repo.get_log_file(session, file_id)
    filters = repo.EntryFilters(
        file_id=file_id, levels=level, services=service, search=search or None,
        start=start, end=end, is_anomaly=is_anomaly,
    )
    entries, total = repo.list_entries(session, filters, sort, pages.page, pages.page_size)
    return Page.build([LogEntryOut.model_validate(e) for e in entries], total, pages.page, pages.page_size)


@router.get("/entries/{entry_id}", response_model=LogEntryDetail, summary="Get one entry with its raw line")
def get_entry(entry_id: int, session: DbSession) -> LogEntry:
    entry = session.get(LogEntry, entry_id)
    if entry is None:
        raise NotFoundError(f"Log entry {entry_id} not found.")
    return entry


@router.get("/services", response_model=list[str], summary="Distinct service names (for filters)")
def list_services(session: DbSession, file_id: int | None = None) -> list[str]:
    return repo.list_services(session, file_id)
