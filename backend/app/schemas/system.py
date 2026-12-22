from __future__ import annotations

from pydantic import BaseModel


class HealthOut(BaseModel):
    status: str
    database: str
    version: str


class SettingsOut(BaseModel):
    environment: str
    max_upload_mb: int
    allowed_extensions: list[str]
    model_version: str
    llm_provider: str
    llm_configured: bool  # the key itself is never returned
    llm_model: str | None


class ModelInfoOut(BaseModel):
    model_version: str
    scorer: str
    trained: bool
    scoring_mode: str
    threshold: float | None
    trained_at: str | None
    training_rows: int | None
    metrics: dict[str, object] | None
