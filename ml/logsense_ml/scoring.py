"""Scorer interface used by the ingestion pipeline.

Phase 2 ships only `NullScorer`, which flags nothing. Phase 3 adds the
Isolation Forest scorer implementing the same protocol, so the backend does
not change when the model arrives.

Scores are *uncalibrated* anomaly scores (higher = more unusual), never
probabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from .preprocessing import CleanRecord


@dataclass(slots=True)
class DetectionReason:
    """A single, observed reason why a record was flagged."""

    feature: str
    description: str
    value: float | str | None = None
    baseline: float | str | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "feature": self.feature,
            "description": self.description,
            "value": self.value,
            "baseline": self.baseline,
        }


@dataclass(slots=True)
class ScoreResult:
    scores: list[float]
    is_anomaly: list[bool]
    percentiles: list[float]
    threshold: float
    model_version: str
    reasons: dict[int, list[DetectionReason]] = field(default_factory=dict)


class Scorer(Protocol):
    def score(self, records: list[CleanRecord]) -> ScoreResult: ...


class NullScorer:
    """Placeholder scorer: assigns score 0 and flags nothing."""

    model_version = "none"

    def score(self, records: list[CleanRecord]) -> ScoreResult:
        n = len(records)
        return ScoreResult(
            scores=[0.0] * n,
            is_anomaly=[False] * n,
            percentiles=[0.0] * n,
            threshold=float("inf"),
            model_version=self.model_version,
        )
