from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.models.enums import AnomalyStatus, ErrorCategory, ExplanationSource, LogLevel
from app.schemas.common import ORMModel
from app.schemas.logs import LogEntryOut


class DetectionReasonOut(BaseModel):
    feature: str
    description: str
    value: float | str | None = None
    baseline: float | str | None = None


class AnomalyListItem(BaseModel):
    id: int
    log_entry_id: int
    log_file_id: int
    timestamp: datetime | None
    level: LogLevel
    service: str
    message: str
    error_category: ErrorCategory | None
    anomaly_score: float = Field(description="Uncalibrated anomaly score; higher = more unusual. Not a probability.")
    score_percentile: float = Field(description="Rank of the score among this file's entries (0-100).")
    status: AnomalyStatus
    potential_impact: str | None
    top_reason: str | None
    has_explanation: bool


class PossibleCause(BaseModel):
    cause: str
    rationale: str


class Explanation(BaseModel):
    """Structured explanation. Observed facts are separated from hypotheses."""

    observed_facts: list[str]
    what_happened: str
    why_unusual: str
    possible_causes: list[PossibleCause] = Field(description="Hypotheses, not verified facts.")
    potential_impact: str
    troubleshooting_steps: list[str] = Field(description="Suggestions only; never executed automatically.")
    limitations: str


class ExplanationOut(BaseModel):
    anomaly_id: int
    source: ExplanationSource
    model: str | None
    generated_at: datetime
    cached: bool
    explanation: Explanation
    notice: str | None = Field(
        default=None, description="Why the rule-based fallback was used instead of the LLM, if it was."
    )


class RelatedContext(BaseModel):
    window_minutes: int
    same_service_events: list[LogEntryOut]
    same_template_count: int
    same_service_error_count: int


class AnomalyDetail(ORMModel):
    id: int
    status: AnomalyStatus
    anomaly_score: float
    score_percentile: float
    threshold: float
    detection_reasons: list[DetectionReasonOut]
    potential_impact: str | None
    created_at: datetime
    entry: LogEntryOut
    raw_line: str
    template: str
    file_name: str
    related: RelatedContext
    explanation: ExplanationOut | None


class AnomalyStatusUpdate(BaseModel):
    status: AnomalyStatus


AnomalySort = Literal["score_desc", "score_asc", "time_desc", "time_asc"]
