"""FastAPI application factory."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from logsense_ml.model import IsolationForestScorer, LogAnomalyModel
from logsense_ml.scoring import NullScorer, Scorer
from sqlalchemy.orm import Session, sessionmaker

from app.api.routes import anomalies, dashboard, errors, logs, reports, system
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.db.session import build_engine, build_session_factory
from app.llm.providers import LLMProvider, build_provider
from app.services.demo import start_demo_seeding
from app.web import mount_web_ui

API_DESCRIPTION = """
LogSense ingests application/server logs, detects anomalous events with an
Isolation Forest model, groups recurring errors and explains anomalies.

* All list endpoints are paginated (`page`, `page_size`) and return
  `{items, total, page, page_size, pages}`.
* Errors use the envelope `{"error": {"code", "message", "details"}}`.
* Anomaly scores are **uncalibrated** (higher = more unusual), never probabilities.
"""

TAGS = [
    {"name": "Logs", "description": "Upload files and explore parsed log entries."},
    {"name": "Dashboard", "description": "Aggregated statistics for the overview page."},
    {"name": "Anomalies", "description": "Detected anomalies, context and explanations."},
    {"name": "Error Patterns", "description": "Recurring errors grouped by category and template."},
    {"name": "Reports", "description": "CSV and PDF exports."},
    {"name": "System", "description": "Health, settings and model information."},
]


logger = logging.getLogger(__name__)


def load_scorer(settings: Settings) -> Scorer:
    """Load the trained model; fall back to NullScorer (no detection) if unavailable."""
    path = settings.model_path
    if not path.is_file():
        logger.warning("Model artifact %s not found; anomaly detection disabled. "
                       "Run `python ml/scripts/train.py` to create it.", path)
        return NullScorer()
    try:
        model = LogAnomalyModel.load(path)
    except Exception:  # noqa: BLE001 - a corrupt artifact must not stop the API
        logger.exception("Failed to load model artifact %s; anomaly detection disabled.", path)
        return NullScorer()
    logger.info("Loaded anomaly model %s (threshold %.4f)", model.version, model.threshold)
    return IsolationForestScorer(
        model,
        mode=settings.scoring_mode,
        per_file_min_entries=settings.per_file_min_entries,
        min_coverage=settings.min_template_coverage,
        per_file_max_rate=settings.per_file_max_anomaly_rate,
    )


def create_app(
    settings: Settings | None = None,
    session_factory: sessionmaker[Session] | None = None,
    scorer: Scorer | None = None,
    llm_provider: LLMProvider | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(
        level=settings.log_level.upper(),
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.demo_seed_file is not None:
            start_demo_seeding(app.state.session_factory, app.state.scorer, settings)
        yield

    app = FastAPI(
        lifespan=lifespan,
        title=settings.app_name,
        version="0.1.0",
        description=API_DESCRIPTION,
        openapi_tags=TAGS,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.settings = settings
    app.state.session_factory = session_factory or build_session_factory(build_engine(settings.database_url))
    app.state.scorer = scorer or load_scorer(settings)
    app.state.llm_provider = llm_provider or build_provider(settings)
    if app.state.llm_provider is not None:
        logger.info("AI explanations enabled: %s / %s", app.state.llm_provider.name, app.state.llm_provider.model)
    else:
        logger.info("AI explanations disabled; using the rule-based engine.")

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )
    register_exception_handlers(app)

    api = APIRouter(prefix="/api")
    for module in (logs, dashboard, anomalies, errors, reports, system):
        api.include_router(module.router)
    app.include_router(api)
    if settings.static_dir is not None:
        mount_web_ui(app, settings.static_dir)
    return app
