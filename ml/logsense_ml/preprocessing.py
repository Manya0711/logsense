"""Clean parsed records: normalise levels/services, fill gaps, drop duplicates, add templates."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from .parsing import ParsedRecord
from .templates import template_hash, to_template

LEVELS: tuple[str, ...] = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL", "UNKNOWN")
LEVEL_RANK: dict[str, int] = {"UNKNOWN": 1, "DEBUG": 0, "INFO": 1, "WARNING": 2, "ERROR": 3, "CRITICAL": 4}

_LEVEL_SYNONYMS: dict[str, str] = {
    "TRACE": "DEBUG", "DEBUG": "DEBUG", "DBG": "DEBUG", "D": "DEBUG", "VERBOSE": "DEBUG",
    "INFO": "INFO", "INFORMATION": "INFO", "NOTICE": "INFO", "I": "INFO",
    "WARN": "WARNING", "WARNING": "WARNING", "W": "WARNING",
    "ERROR": "ERROR", "ERR": "ERROR", "E": "ERROR", "SEVERE": "ERROR",
    "CRITICAL": "CRITICAL", "CRIT": "CRITICAL", "FATAL": "CRITICAL", "F": "CRITICAL",
    "ALERT": "CRITICAL", "EMERG": "CRITICAL", "EMERGENCY": "CRITICAL", "PANIC": "CRITICAL",
}
# Syslog numeric priorities 0-7.
_SYSLOG_NUMERIC = {"0": "CRITICAL", "1": "CRITICAL", "2": "CRITICAL", "3": "ERROR",
                   "4": "WARNING", "5": "INFO", "6": "INFO", "7": "DEBUG"}

_SERVICE_CLEAN = re.compile(r"[^a-z0-9_.\-/]+")
UNKNOWN_SERVICE = "unknown"


def normalize_level(raw: str | None) -> str:
    """Map any level spelling (WARN, warning, Fatal, 3, ...) to the canonical set."""
    if raw is None:
        return "UNKNOWN"
    token = str(raw).strip().strip("[]():").upper()
    if token in _SYSLOG_NUMERIC:
        return _SYSLOG_NUMERIC[token]
    return _LEVEL_SYNONYMS.get(token, "UNKNOWN")


def normalize_service(raw: str | None) -> str:
    if raw is None:
        return UNKNOWN_SERVICE
    cleaned = _SERVICE_CLEAN.sub("-", str(raw).strip().lower()).strip("-")
    return cleaned[:100] or UNKNOWN_SERVICE


@dataclass(slots=True)
class CleanRecord:
    line_number: int
    raw_line: str
    message: str
    timestamp: datetime | None
    timestamp_inferred: bool
    level: str
    service: str
    template: str
    template_hash: str
    http_status: int | None
    latency_ms: float | None


@dataclass(slots=True)
class CleanResult:
    records: list[CleanRecord] = field(default_factory=list)
    duplicate_count: int = 0
    invalid_count: int = 0
    inferred_timestamp_count: int = 0


def _fill_timestamps(records: list[ParsedRecord]) -> list[tuple[datetime | None, bool]]:
    """Forward-fill missing timestamps from the previous line; back-fill a leading gap.

    Log lines are written in order, so the previous line's time is the best
    available estimate. Filled values are flagged so the UI can show them.
    """
    filled: list[tuple[datetime | None, bool]] = []
    last: datetime | None = None
    for record in records:
        if record.timestamp is not None:
            last = record.timestamp
            filled.append((record.timestamp, False))
        else:
            filled.append((last, last is not None))
    first_known = next((ts for ts, _ in filled if ts is not None), None)
    if first_known is not None:
        filled = [(first_known, True) if ts is None else (ts, inf) for ts, inf in filled]
    return filled


def clean_records(records: list[ParsedRecord]) -> CleanResult:
    """Normalise, validate and de-duplicate parsed records (input order preserved)."""
    result = CleanResult()
    seen: set[tuple[object, ...]] = set()
    timestamps = _fill_timestamps(records)

    for record, (timestamp, inferred) in zip(records, timestamps):
        message = record.message.strip()
        if not message:
            result.invalid_count += 1
            continue
        level = normalize_level(record.level)
        service = normalize_service(record.service)

        key = (record.timestamp, service, level, message)
        # Only de-duplicate when the line had its own timestamp: identical
        # untimed lines may be genuinely repeated events.
        if record.timestamp is not None:
            if key in seen:
                result.duplicate_count += 1
                continue
            seen.add(key)

        template = to_template(message)
        result.records.append(
            CleanRecord(
                line_number=record.line_number,
                raw_line=record.raw_line,
                message=message,
                timestamp=timestamp,
                timestamp_inferred=inferred,
                level=level,
                service=service,
                template=template[:1000],
                template_hash=template_hash(template),
                http_status=record.http_status,
                latency_ms=record.latency_ms,
            )
        )
        if inferred:
            result.inferred_timestamp_count += 1
    return result
