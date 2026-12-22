"""Enumerations stored as VARCHAR + CHECK constraint (portable and easy to extend)."""

from __future__ import annotations

from enum import StrEnum

import sqlalchemy as sa


class FileStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"
    UNKNOWN = "UNKNOWN"


class AnomalyStatus(StrEnum):
    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class ErrorCategory(StrEnum):
    DB_CONNECTION = "DB_CONNECTION"
    AUTH_FAILURE = "AUTH_FAILURE"
    HTTP_5XX = "HTTP_5XX"
    TIMEOUT = "TIMEOUT"
    MEMORY = "MEMORY"
    OTHER = "OTHER"


class ExplanationSource(StrEnum):
    LLM = "llm"
    RULE_BASED = "rule_based"


def enum_column_type(enum_cls: type[StrEnum], name: str) -> sa.Enum:
    """Non-native enum: VARCHAR with a named CHECK constraint, values = enum values."""
    return sa.Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=max(len(m.value) for m in enum_cls),
        values_callable=lambda cls: [m.value for m in cls],
        validate_strings=True,
    )
