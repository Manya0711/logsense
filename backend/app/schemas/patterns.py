from __future__ import annotations

from datetime import datetime

from app.models.enums import ErrorCategory
from app.schemas.common import ORMModel


class ErrorPatternOut(ORMModel):
    id: int
    log_file_id: int
    category: ErrorCategory
    signature: str
    template: str
    sample_message: str
    occurrence_count: int
    services: list[str]
    first_seen: datetime | None
    last_seen: datetime | None


class CategorySummary(ORMModel):
    category: ErrorCategory
    patterns: int
    occurrences: int
