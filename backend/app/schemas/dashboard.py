from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Bucket = Literal["minute", "hour", "day"]


class KPIs(BaseModel):
    files_processed: int
    total_logs: int
    normal_events: int
    anomalies: int
    error_count: int
    critical_count: int
    warning_count: int
    anomaly_percentage: float  # share of events flagged, 0-100 (not a probability)


class TimeBucket(BaseModel):
    bucket: datetime
    total: int
    anomalies: int
    errors: int


class LevelCount(BaseModel):
    level: str
    count: int


class ServiceStat(BaseModel):
    service: str
    total: int
    anomalies: int
    errors: int


class TopError(BaseModel):
    category: str
    template: str
    sample_message: str
    count: int
    last_seen: datetime | None


class DashboardSummary(BaseModel):
    kpis: KPIs
    time_range_start: datetime | None
    time_range_end: datetime | None
    bucket: Bucket
    volume_over_time: list[TimeBucket]
    severity_distribution: list[LevelCount]
    service_distribution: list[ServiceStat]
    top_errors: list[TopError]
    model_version: str | None
