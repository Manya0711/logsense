"""Rule-based error categorisation and grouping of recurring errors by template."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

from .preprocessing import CleanRecord

ERROR_CATEGORIES: tuple[str, ...] = (
    "DB_CONNECTION", "AUTH_FAILURE", "HTTP_5XX", "TIMEOUT", "MEMORY", "OTHER",
)

def _either_order(subject: str, failure: str, gap: int, extra: str = "") -> re.Pattern[str]:
    """Match `subject ... failure` or `failure ... subject` within `gap` characters."""
    parts = [rf"{subject}.{{0,{gap}}}{failure}", rf"{failure}.{{0,{gap}}}{subject}"]
    if extra:
        parts.append(extra)
    return re.compile("(?i)" + "|".join(parts))


# Evaluated in order; the first match wins. MEMORY and DB_CONNECTION come
# before TIMEOUT so "db connection timeout" is classed as a database problem.
_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("MEMORY", re.compile(
        r"(?i)out of memory|\bOOM\b|OutOfMemoryError|heap space|cannot allocate memory|"
        r"memory (?:limit|exhausted|pressure)|oom[-_ ]?kill")),
    ("DB_CONNECTION", _either_order(
        r"(?:database|\bdb\b|postgres\w*|mysql|mongo\w*|redis|jdbc|\bsql\b|connection pool)",
        r"(?:connect\w*|refused|unavailable|exhausted|lost|reset|unreachable|timed? ?out)",
        60,
        extra=r"could not connect to (?:server|database)|too many connections",
    )),
    ("AUTH_FAILURE", _either_order(
        r"(?:auth\w*|login|sign[- ]?in|credentials?|password|token|jwt|session)",
        r"(?:fail\w*|invalid|denied|expired|reject\w*|unauthori[sz]ed|mismatch)",
        40,
        extra=r"\bunauthori[sz]ed\b|\bforbidden\b|access denied|\b40[13]\b",
    )),
    ("TIMEOUT", re.compile(
        r"(?i)time[d -]?out|timed out|deadline exceeded|\b504\b|took too long")),
    ("HTTP_5XX", re.compile(
        r"(?i)\b5\d{2}\b.{0,40}(?:error|internal|unavailable|gateway)|internal server error|"
        r"service unavailable|bad gateway")),
]

_ERROR_LEVELS = {"ERROR", "CRITICAL"}


def categorize(message: str, level: str, http_status: int | None = None) -> str | None:
    """Return an error category, or None if the record is not an error.

    A record is an error if its level is ERROR/CRITICAL, its HTTP status is 5xx,
    or (at WARNING) it matches one of the specific failure rules.
    """
    for category, pattern in _RULES:
        if pattern.search(message):
            if level in _ERROR_LEVELS or level == "WARNING" or (http_status or 0) >= 400:
                return category
            break
    if http_status is not None and http_status >= 500:
        return "HTTP_5XX"
    if level in _ERROR_LEVELS:
        return "OTHER"
    return None


@dataclass(slots=True)
class PatternGroup:
    category: str
    signature: str
    template: str
    sample_message: str
    occurrence_count: int = 0
    services: set[str] = field(default_factory=set)
    first_seen: datetime | None = None
    last_seen: datetime | None = None


def group_error_patterns(records: list[CleanRecord]) -> list[PatternGroup]:
    """Group error records by (category, template hash), most frequent first."""
    groups: dict[tuple[str, str], PatternGroup] = {}
    for record in records:
        category = categorize(record.message, record.level, record.http_status)
        if category is None:
            continue
        key = (category, record.template_hash)
        group = groups.get(key)
        if group is None:
            group = PatternGroup(
                category=category,
                signature=record.template_hash,
                template=record.template,
                sample_message=record.message[:1000],
            )
            groups[key] = group
        group.occurrence_count += 1
        group.services.add(record.service)
        if record.timestamp is not None:
            if group.first_seen is None or record.timestamp < group.first_seen:
                group.first_seen = record.timestamp
            if group.last_seen is None or record.timestamp > group.last_seen:
                group.last_seen = record.timestamp
    return sorted(groups.values(), key=lambda g: g.occurrence_count, reverse=True)
