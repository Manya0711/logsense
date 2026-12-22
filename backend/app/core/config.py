"""Application settings loaded from environment variables (and an optional .env file)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_ROOT / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        validate_by_name=True,
    )

    app_name: str = "LogSense API"
    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    # Required: no credentials are hard-coded. See .env.example.
    database_url: str = Field(..., description="SQLAlchemy URL, e.g. postgresql+psycopg://...")

    upload_dir: Path = PROJECT_ROOT / "data" / "uploads"
    model_dir: Path = PROJECT_ROOT / "models"
    model_version: str = "if-v1"
    # auto: trained model for familiar logs; per-file model for unfamiliar large files.
    scoring_mode: Literal["auto", "baseline", "per_file"] = "auto"
    per_file_min_entries: int = Field(500, ge=50)
    min_template_coverage: float = Field(0.5, ge=0.0, le=1.0)
    per_file_max_anomaly_rate: float = Field(0.05, gt=0.0, le=0.5)
    max_upload_mb: int = Field(50, ge=1, le=1024)
    allowed_extensions: tuple[str, ...] = (".log", ".txt", ".csv")

    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    default_user_email: str = "demo@logsense.local"

    # AI explanations. LLM_PROVIDER=none (default) or a missing key => rule-based only.
    # The key is read from LLM_API_KEY or ANTHROPIC_API_KEY and is never returned by the API.
    llm_provider: Literal["none", "anthropic"] = "none"
    llm_api_key: SecretStr | None = Field(
        default=None, validation_alias=AliasChoices("LLM_API_KEY", "ANTHROPIC_API_KEY")
    )
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"
    llm_timeout_seconds: float = Field(60.0, ge=5.0, le=600.0)
    # Let the API retry on another model if the requested one declines (safety refusal).
    llm_refusal_fallback: bool = True

    # Single-service deployments (e.g. Render): serve the built web UI from this folder.
    # Unset = API only (the Compose setup serves the UI from nginx instead).
    static_dir: Path | None = None
    # Demo deployments: a log file processed once at start-up while the database has no data.
    demo_seed_file: Path | None = None

    @field_validator("database_url", mode="before")
    @classmethod
    def _psycopg_driver(cls, value: object) -> object:
        # Hosts such as Render hand out postgres:// or postgresql:// URLs; use psycopg 3.
        if isinstance(value, str):
            for prefix in ("postgres://", "postgresql://"):
                if value.startswith(prefix):
                    return "postgresql+psycopg://" + value[len(prefix):]
        return value

    @field_validator("static_dir", "demo_seed_file", mode="before")
    @classmethod
    def _blank_path_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("llm_api_key", mode="before")
    @classmethod
    def _blank_key_is_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def model_path(self) -> Path:
        return self.model_dir / f"{self.model_version}.joblib"

    @property
    def llm_configured(self) -> bool:
        key = self.llm_api_key.get_secret_value().strip() if self.llm_api_key else ""
        return self.llm_provider != "none" and bool(key)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # values come from the environment
