from __future__ import annotations

from datetime import datetime

from app.models.enums import ErrorCategory, FileStatus, LogLevel
from app.schemas.common import ORMModel


class LogFileOut(ORMModel):
    id: int
    original_filename: str
    file_format: str
    detected_format: str | None
    size_bytes: int
    status: FileStatus
    error_message: str | None
    total_lines: int
    parsed_count: int
    invalid_count: int
    duplicate_count: int
    anomaly_count: int
    error_count: int
    model_version: str | None
    uploaded_at: datetime
    processing_started_at: datetime | None
    processed_at: datetime | None


class LogEntryOut(ORMModel):
    id: int
    log_file_id: int
    line_number: int
    timestamp: datetime | None
    timestamp_inferred: bool
    level: LogLevel
    service: str
    message: str
    http_status: int | None
    latency_ms: float | None
    error_category: ErrorCategory | None
    anomaly_score: float
    is_anomaly: bool


class LogEntryDetail(LogEntryOut):
    raw_line: str
    template: str
