from __future__ import annotations

import json
import logging
from typing import Annotated

from fastapi import APIRouter, Depends
from logsense_ml import __version__ as ml_version
from logsense_ml.scoring import Scorer
from sqlalchemy import text

from app.api.deps import DbSession, SettingsDep, get_scorer
from app.schemas.system import HealthOut, ModelInfoOut, SettingsOut

router = APIRouter(tags=["System"])
logger = logging.getLogger(__name__)


@router.get("/health", response_model=HealthOut, summary="Liveness and database check")
def health(session: DbSession) -> HealthOut:
    try:
        session.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:  # noqa: BLE001
        logger.exception("Database health check failed")
        db_status = "unavailable"
    return HealthOut(status="ok" if db_status == "ok" else "degraded", database=db_status, version=ml_version)


@router.get("/settings", response_model=SettingsOut, summary="Runtime configuration (no secrets)")
def get_settings(settings: SettingsDep, scorer: Annotated[Scorer, Depends(get_scorer)]) -> SettingsOut:
    return SettingsOut(
        environment=settings.environment,
        max_upload_mb=settings.max_upload_mb,
        allowed_extensions=list(settings.allowed_extensions),
        model_version=getattr(scorer, "model_version", "unknown"),
        llm_provider=settings.llm_provider,
        llm_configured=settings.llm_configured,
        llm_model=settings.llm_model,
    )


@router.get("/model/info", response_model=ModelInfoOut, summary="Anomaly model version and evaluation metrics")
def model_info(settings: SettingsDep, scorer: Annotated[Scorer, Depends(get_scorer)]) -> ModelInfoOut:
    version = getattr(scorer, "model_version", "unknown")
    metrics_path = settings.model_dir / f"metrics_{version}.json"
    metrics = None
    if metrics_path.is_file():
        try:
            metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            logger.warning("Could not read metrics file %s", metrics_path)
    baseline = getattr(scorer, "baseline", None)
    return ModelInfoOut(
        model_version=version,
        scorer=type(scorer).__name__,
        trained=baseline is not None,
        scoring_mode=getattr(scorer, "mode", "none"),
        threshold=baseline.threshold if baseline else None,
        trained_at=baseline.trained_at if baseline else None,
        training_rows=baseline.training_rows if baseline else None,
        metrics=metrics,
    )
