"""Parse raw log text (structured or unstructured) into ParsedRecord objects.

Supported line formats, tried in order:
  json      {"timestamp": ..., "level": ..., "service": ..., "message": ...}
  standard  2024-05-01 12:00:00,123 ERROR [auth-service] message
            2024-05-01T12:00:00Z [ERROR] auth-service: message
  svcfirst  2024-05-01 12:00:00 [auth-service] ERROR message
  access    Apache/Nginx common/combined log format (+ optional request time)
  syslog    May  1 12:00:00 host sshd[123]: message
  raw       anything else with text: kept, level/timestamp inferred if possible

CSV files are parsed with a header-based column mapping instead.
Indented continuation lines (stack traces) are appended to the previous record.
"""

from __future__ import annotations

import csv
import io
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone

MAX_MESSAGE_CHARS = 4000
MAX_LINE_CHARS = 65_536

KNOWN_LEVEL_TOKENS = {
    "TRACE", "DEBUG", "INFO", "INFORMATION", "NOTICE", "WARN", "WARNING", "ERROR", "ERR",
    "SEVERE", "CRITICAL", "CRIT", "FATAL", "ALERT", "EMERG", "EMERGENCY", "PANIC",
}


@dataclass(slots=True)
class ParsedRecord:
    line_number: int
    raw_line: str
    message: str
    timestamp: datetime | None = None
    level: str | None = None
    service: str | None = None
    http_status: int | None = None
    latency_ms: float | None = None
    fmt: str = "raw"


@dataclass(slots=True)
class ParseResult:
    records: list[ParsedRecord] = field(default_factory=list)
    total_lines: int = 0
    invalid_count: int = 0
    detected_format: str = "unknown"


# --------------------------------------------------------------------------- #
# Timestamp helpers
# --------------------------------------------------------------------------- #
_ISO_TS = r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"


def parse_timestamp(value: object) -> datetime | None:
    """Parse ISO-8601 strings or epoch seconds/milliseconds; return aware UTC datetime."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if value > 1e11 else value
        try:
            return datetime.fromtimestamp(seconds, tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    text = str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{9,13}(?:\.\d+)?", text):
        return parse_timestamp(float(text))
    text = text.replace(",", ".")
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # fromisoformat accepts "+0000" only from 3.11; normalise to "+00:00".
    text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text)
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        for fmt in ("%d/%m/%Y %H:%M:%S", "%m/%d/%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
            try:
                dt = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        else:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# --------------------------------------------------------------------------- #
# Field extraction from free text
# --------------------------------------------------------------------------- #
_HTTP_STATUS = re.compile(r"(?i)\b(?:status(?:[_ ]code)?|http(?:/\d\.\d)?)[\s=:/\"]*([2-5]\d{2})\b")
_LATENCY = re.compile(
    r"(?i)\b(?:latency|duration|took|elapsed|response[_ ]time|after|in|rt)[\s=:]*"
    r"(\d+(?:\.\d+)?)\s?(ms|s|sec|seconds)\b"
)
_INLINE_LEVEL = re.compile(
    r"(?:^|[\s\[(<|])(" + "|".join(sorted(KNOWN_LEVEL_TOKENS, key=len, reverse=True)) + r")(?:[\])>|:]|\s)"
)


def extract_http_status(message: str) -> int | None:
    match = _HTTP_STATUS.search(message)
    return int(match.group(1)) if match else None


def extract_latency_ms(message: str) -> float | None:
    match = _LATENCY.search(message)
    if not match:
        return None
    value = float(match.group(1))
    return value if match.group(2).lower() == "ms" else value * 1000.0


# --------------------------------------------------------------------------- #
# Line parsers
# --------------------------------------------------------------------------- #
_STANDARD = re.compile(
    rf"^\[?(?P<ts>{_ISO_TS})\]?\s+\[?(?P<level>[A-Za-z]+)\]?\s+"
    r"(?:\[(?P<svc>[\w.\-/]+)\]:?|(?P<svc2>[a-z][a-z0-9]*[-_.][a-z0-9_.\-/]*):)?\s*(?P<msg>.*)$"
)
_SVC_FIRST = re.compile(
    rf"^\[?(?P<ts>{_ISO_TS})\]?\s+\[(?P<svc>[\w.\-/]+)\]\s+\[?(?P<level>[A-Za-z]+)\]?:?\s+(?P<msg>.*)$"
)
_ACCESS = re.compile(
    r'^(?P<ip>\S+) \S+ \S+ \[(?P<ts>[^\]]+)\] "(?P<req>[^"]*)" (?P<status>\d{3}) (?P<size>\S+)'
    r'(?: "[^"]*" "[^"]*")?(?:\s+(?P<rt>\d+(?:\.\d+)?))?\s*$'
)
_SYSLOG = re.compile(
    r"^(?P<ts>[A-Z][a-z]{2}\s+\d{1,2} \d{2}:\d{2}:\d{2}) (?P<host>\S+) "
    r"(?P<svc>[\w.\-/]+)(?:\[\d+\])?: (?P<msg>.*)$"
)


def _is_level(token: str | None) -> bool:
    return token is not None and token.upper() in KNOWN_LEVEL_TOKENS


def _parse_json(line: str, n: int) -> ParsedRecord | None:
    if not line.startswith("{"):
        return None
    try:
        data = json.loads(line)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict):
        return None
    lowered = {str(k).lower(): v for k, v in data.items()}

    def pick(*keys: str) -> object:
        for key in keys:
            if lowered.get(key) not in (None, ""):
                return lowered[key]
        return None

    message = pick("message", "msg", "log", "text", "event")
    if message is None:
        return None
    status = pick("status", "status_code", "http_status")
    latency = pick("latency_ms", "duration_ms", "response_time_ms", "elapsed_ms")
    record = ParsedRecord(
        line_number=n,
        raw_line=line,
        message=str(message),
        timestamp=parse_timestamp(pick("timestamp", "@timestamp", "time", "ts", "datetime", "date")),
        level=_str_or_none(pick("level", "severity", "lvl", "loglevel", "log_level")),
        service=_str_or_none(pick("service", "app", "application", "component", "logger", "source")),
        fmt="json",
    )
    record.http_status = _int_or_none(status)
    record.latency_ms = _float_or_none(latency)
    return record


def _parse_standard(line: str, n: int) -> ParsedRecord | None:
    for pattern, fmt in ((_SVC_FIRST, "svcfirst"), (_STANDARD, "standard")):
        match = pattern.match(line)
        if match and _is_level(match.group("level")):
            groups = match.groupdict()
            return ParsedRecord(
                line_number=n,
                raw_line=line,
                message=groups["msg"],
                timestamp=parse_timestamp(groups["ts"]),
                level=groups["level"],
                service=groups.get("svc") or groups.get("svc2"),
                fmt=fmt,
            )
    return None


def _parse_access(line: str, n: int) -> ParsedRecord | None:
    match = _ACCESS.match(line)
    if not match:
        return None
    try:
        ts = datetime.strptime(match.group("ts"), "%d/%b/%Y:%H:%M:%S %z").astimezone(timezone.utc)
    except ValueError:
        ts = None
    status = int(match.group("status"))
    level = "ERROR" if status >= 500 else "WARNING" if status >= 400 else "INFO"
    rt = match.group("rt")
    latency = None
    if rt is not None:
        value = float(rt)
        # Nginx $request_time is seconds with a decimal point; Apache %D is integer microseconds.
        latency = value * 1000.0 if "." in rt else value / 1000.0
    return ParsedRecord(
        line_number=n,
        raw_line=line,
        message=f'{match.group("req")} -> {status} from {match.group("ip")}',
        timestamp=ts,
        level=level,
        service="http-server",
        http_status=status,
        latency_ms=latency,
        fmt="access",
    )


def _parse_syslog(line: str, n: int, year: int) -> ParsedRecord | None:
    match = _SYSLOG.match(line)
    if not match:
        return None
    try:
        ts = datetime.strptime(f"{year} {match.group('ts')}", "%Y %b %d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )
    except ValueError:
        ts = None
    message = match.group("msg")
    level_match = _INLINE_LEVEL.search(f" {message} ")
    return ParsedRecord(
        line_number=n,
        raw_line=line,
        message=message,
        timestamp=ts,
        level=level_match.group(1) if level_match else None,
        service=match.group("svc"),
        fmt="syslog",
    )


def _parse_raw(line: str, n: int) -> ParsedRecord:
    ts_match = re.search(_ISO_TS, line)
    level_match = _INLINE_LEVEL.search(f" {line} ")
    return ParsedRecord(
        line_number=n,
        raw_line=line,
        message=line,
        timestamp=parse_timestamp(ts_match.group(0)) if ts_match else None,
        level=level_match.group(1) if level_match else None,
        fmt="raw",
    )


_CONTINUATION = re.compile(r"^(?:\s+\S|Caused by:|Traceback \(most recent call last\)|\s*at \S)")


def _has_text(line: str) -> bool:
    return any(ch.isalnum() for ch in line)


def _finalise(record: ParsedRecord) -> ParsedRecord:
    record.message = record.message.strip()[:MAX_MESSAGE_CHARS]
    if record.http_status is None:
        record.http_status = extract_http_status(record.message)
    if record.latency_ms is None:
        record.latency_ms = extract_latency_ms(record.message)
    return record


def parse_lines(text: str, reference_year: int | None = None) -> ParseResult:
    """Parse newline-delimited log text."""
    year = reference_year or datetime.now(timezone.utc).year
    result = ParseResult()
    formats: Counter[str] = Counter()
    previous: ParsedRecord | None = None

    for n, raw in enumerate(text.splitlines(), start=1):
        result.total_lines += 1
        line = raw.rstrip("\r\n")
        if not line.strip():
            continue  # blank lines are layout, not records
        if len(line) > MAX_LINE_CHARS or not _has_text(line):
            result.invalid_count += 1
            continue

        stripped = line.strip()
        record = (
            _parse_json(stripped, n)
            or _parse_standard(stripped, n)
            or _parse_access(stripped, n)
            or _parse_syslog(stripped, n, year)
        )
        if record is None and previous is not None and _CONTINUATION.match(line):
            previous.message = f"{previous.message}\n{stripped}"[:MAX_MESSAGE_CHARS]
            previous.raw_line = f"{previous.raw_line}\n{line}"
            continue
        if record is None:
            record = _parse_raw(stripped, n)

        formats[record.fmt] += 1
        result.records.append(record)
        previous = record

    for record in result.records:
        _finalise(record)
    result.detected_format = formats.most_common(1)[0][0] if formats else "unknown"
    return result


# --------------------------------------------------------------------------- #
# CSV
# --------------------------------------------------------------------------- #
_CSV_ALIASES: dict[str, tuple[str, ...]] = {
    "timestamp": ("timestamp", "@timestamp", "time", "datetime", "date", "ts", "event_time"),
    "level": ("level", "severity", "log_level", "loglevel", "lvl", "priority"),
    "service": ("service", "service_name", "app", "application", "component", "source", "logger"),
    "message": ("message", "msg", "log", "text", "event", "description", "content"),
    "http_status": ("status", "status_code", "http_status"),
    "latency_ms": ("latency_ms", "duration_ms", "response_time_ms", "elapsed_ms", "latency"),
}


class CSVFormatError(ValueError):
    """Raised when a CSV file has no usable message column."""


def parse_csv(text: str) -> ParseResult:
    """Parse CSV with a header row; columns are mapped by common aliases."""
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise CSVFormatError("CSV file has no header row.")
    header = {name.strip().lower(): name for name in reader.fieldnames if name}
    mapping: dict[str, str] = {}
    for target, aliases in _CSV_ALIASES.items():
        for alias in aliases:
            if alias in header:
                mapping[target] = header[alias]
                break
    if "message" not in mapping:
        raise CSVFormatError(
            "CSV must contain a message column (one of: " + ", ".join(_CSV_ALIASES["message"]) + ")."
        )

    result = ParseResult(detected_format="csv")
    for n, row in enumerate(reader, start=2):  # line 1 is the header
        result.total_lines += 1
        message = (row.get(mapping["message"]) or "").strip()
        if not message or not _has_text(message):
            result.invalid_count += 1
            continue
        record = ParsedRecord(
            line_number=n,
            raw_line=",".join("" if v is None else str(v) for v in row.values()),
            message=message,
            timestamp=parse_timestamp(row.get(mapping.get("timestamp", ""))),
            level=_str_or_none(row.get(mapping.get("level", ""))),
            service=_str_or_none(row.get(mapping.get("service", ""))),
            http_status=_int_or_none(row.get(mapping.get("http_status", ""))),
            latency_ms=_float_or_none(row.get(mapping.get("latency_ms", ""))),
            fmt="csv",
        )
        result.records.append(_finalise(record))
    return result


def parse_text(text: str, file_format: str, reference_year: int | None = None) -> ParseResult:
    """Entry point: dispatch on file format ('csv' or line-based 'log'/'txt')."""
    if file_format == "csv":
        return parse_csv(text)
    return parse_lines(text, reference_year=reference_year)


# --------------------------------------------------------------------------- #
# Small coercion helpers
# --------------------------------------------------------------------------- #
def _str_or_none(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _int_or_none(value: object) -> int | None:
    try:
        number = int(float(str(value).strip()))
    except (TypeError, ValueError):
        return None
    return number if 100 <= number <= 599 else None


def _float_or_none(value: object) -> float | None:
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None
