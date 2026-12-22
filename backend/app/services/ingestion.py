"""Upload validation/storage and the background processing pipeline.

Pipeline: read -> decode -> parse -> clean -> score -> categorise -> group patterns -> persist.
"""

from __future__ import annotations

import logging
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

from fastapi import UploadFile
from logsense_ml.knowledge import assess_impact
from logsense_ml.parsing import CSVFormatError, parse_text
from logsense_ml.patterns import categorize, group_error_patterns
from logsense_ml.preprocessing import clean_records
from logsense_ml.scoring import Scorer
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.core.errors import PayloadTooLarge, UnsupportedMediaType, ValidationFailed
from app.db.base import utcnow
from app.models import (
    AnomalyReport,
    ErrorCategory,
    ErrorPattern,
    FileStatus,
    LogEntry,
    LogFile,
    LogLevel,
)

logger = logging.getLogger(__name__)

CHUNK_SIZE = 1024 * 1024
SNIFF_BYTES = 8192


class IngestionError(Exception):
    """A processing failure whose message is safe to show to the user."""


@dataclass(slots=True)
class StoredUpload:
    original_filename: str
    stored_path: Path
    size_bytes: int
    file_format: str


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def _client_basename(filename: str) -> str:
    """The file name without any client-supplied directories, on every OS.

    `Path(...).name` only splits on the server's own separator, so on Linux a
    Windows path like "..\\..\\win.ini.log" would survive whole. Split on both.
    """
    name = re.split(r"[\\/]", filename)[-1]
    name = _CONTROL_CHARS.sub("", name).strip().lstrip(".")
    return name[:255]


def _validate_filename(filename: str | None, settings: Settings) -> tuple[str, str]:
    if not filename:
        raise ValidationFailed("Uploaded file has no filename.")
    name = _client_basename(filename)
    if not name:
        raise ValidationFailed("Uploaded file has no filename.")
    ext = Path(name).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise UnsupportedMediaType(
            f"Unsupported file type '{ext or 'none'}'. Allowed: {', '.join(settings.allowed_extensions)}."
        )
    return name, ext.lstrip(".")


async def save_upload(upload: UploadFile, settings: Settings) -> StoredUpload:
    """Stream the upload to disk while enforcing size and basic content checks."""
    name, file_format = _validate_filename(upload.filename, settings)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    dest = settings.upload_dir / f"{uuid.uuid4().hex}.{file_format}"

    size = 0
    try:
        with dest.open("wb") as out:
            while chunk := await upload.read(CHUNK_SIZE):
                if size == 0 and b"\x00" in chunk[:SNIFF_BYTES]:
                    raise UnsupportedMediaType("File appears to be binary, not a text log.")
                size += len(chunk)
                if size > settings.max_upload_bytes:
                    raise PayloadTooLarge(f"File exceeds the {settings.max_upload_mb} MB limit.")
                out.write(chunk)
        if size == 0:
            raise ValidationFailed("Uploaded file is empty.")
    except Exception:
        dest.unlink(missing_ok=True)
        raise
    finally:
        await upload.close()

    return StoredUpload(name, dest, size, file_format)


def decode_bytes(data: bytes) -> str:
    """UTF-8 (with or without BOM) first; Latin-1 never fails and keeps every byte."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def process_log_file(
    file_id: int, session_factory: sessionmaker[Session], scorer: Scorer
) -> None:
    """Run the full pipeline for one uploaded file. Never raises; records failures on the row."""
    with session_factory() as session:
        log_file = session.get(LogFile, file_id)
        if log_file is None:
            logger.error("process_log_file: file %s vanished before processing", file_id)
            return
        log_file.status = FileStatus.PROCESSING
        log_file.processing_started_at = utcnow()
        log_file.error_message = None
        session.commit()

        try:
            _run_pipeline(session, log_file, scorer)
            session.commit()
            logger.info(
                "Processed file %s: %s entries, %s anomalies",
                file_id, log_file.parsed_count, log_file.anomaly_count,
            )
        except Exception as exc:  # noqa: BLE001 - every failure must be recorded
            session.rollback()
            if isinstance(exc, (IngestionError, CSVFormatError)):
                message = str(exc)
            else:
                logger.exception("Unexpected failure processing file %s", file_id)
                message = "Processing failed due to an internal error."
            failed = session.get(LogFile, file_id)
            if failed is not None:
                failed.status = FileStatus.FAILED
                failed.error_message = message
                failed.processed_at = utcnow()
                session.commit()


def _run_pipeline(session: Session, log_file: LogFile, scorer: Scorer) -> None:
    path = Path(log_file.stored_path)
    if not path.is_file():
        raise IngestionError("Stored upload is missing on disk.")
    text = decode_bytes(path.read_bytes())

    parsed = parse_text(text, log_file.file_format)
    cleaned = clean_records(parsed.records)
    if not cleaned.records:
        raise IngestionError("No valid log entries were found in the file.")

    result = scorer.score(cleaned.records)
    if len(result.scores) != len(cleaned.records):
        raise RuntimeError("Scorer returned a result of the wrong length.")

    entries: list[LogEntry] = []
    for i, rec in enumerate(cleaned.records):
        category = categorize(rec.message, rec.level, rec.http_status)
        entries.append(
            LogEntry(
                log_file_id=log_file.id,
                line_number=rec.line_number,
                timestamp=rec.timestamp,
                timestamp_inferred=rec.timestamp_inferred,
                level=LogLevel(rec.level),
                service=rec.service,
                message=rec.message,
                raw_line=rec.raw_line,
                template=rec.template,
                template_hash=rec.template_hash,
                http_status=rec.http_status,
                latency_ms=rec.latency_ms,
                error_category=ErrorCategory(category) if category else None,
                anomaly_score=float(result.scores[i]),
                is_anomaly=bool(result.is_anomaly[i]),
            )
        )
    session.add_all(entries)
    session.flush()  # assigns entry ids needed by anomaly reports

    anomaly_count = 0
    for i, entry in enumerate(entries):
        if not entry.is_anomaly:
            continue
        anomaly_count += 1
        reasons = [reason.as_dict() for reason in result.reasons.get(i, [])]
        session.add(
            AnomalyReport(
                log_entry_id=entry.id,
                log_file_id=log_file.id,
                anomaly_score=entry.anomaly_score,
                score_percentile=float(result.percentiles[i]),
                threshold=float(result.threshold),
                detection_reasons=reasons,
                potential_impact=assess_impact(
                    entry.error_category.value if entry.error_category else None, entry.level.value
                )[:500],
            )
        )

    for group in group_error_patterns(cleaned.records):
        session.add(
            ErrorPattern(
                log_file_id=log_file.id,
                category=ErrorCategory(group.category),
                signature=group.signature,
                template=group.template,
                sample_message=group.sample_message,
                occurrence_count=group.occurrence_count,
                services=sorted(group.services),
                first_seen=group.first_seen,
                last_seen=group.last_seen,
            )
        )

    log_file.detected_format = parsed.detected_format
    log_file.total_lines = parsed.total_lines
    log_file.parsed_count = len(entries)
    log_file.invalid_count = parsed.invalid_count + cleaned.invalid_count
    log_file.duplicate_count = cleaned.duplicate_count
    log_file.anomaly_count = anomaly_count
    log_file.error_count = sum(1 for e in entries if e.level in (LogLevel.ERROR, LogLevel.CRITICAL))
    log_file.model_version = result.model_version
    log_file.status = FileStatus.COMPLETED
    log_file.processed_at = utcnow()


INTERRUPTED_MESSAGE = "Processing was interrupted by a server restart. Upload the file again."


def fail_interrupted_files(session: Session) -> int:
    """Mark files left pending/processing by a previous server process as failed.

    Processing runs inside the API process, so a restart abandons it. Call this
    once at start-up, before any worker accepts uploads (see `app.cli`); calling it
    while workers are running would fail files that are still being processed.
    """
    stuck = (
        session.query(LogFile)
        .filter(LogFile.status.in_([FileStatus.PENDING, FileStatus.PROCESSING]))
        .all()
    )
    for log_file in stuck:
        log_file.status = FileStatus.FAILED
        log_file.error_message = INTERRUPTED_MESSAGE
        log_file.processed_at = utcnow()
    session.commit()
    return len(stuck)
