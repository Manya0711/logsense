from __future__ import annotations

import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import MetaData, create_engine, inspect

from app.core.config import Settings
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_health(client: TestClient) -> None:
    assert client.get("/api/health").json()["database"] == "ok"


def test_settings_never_expose_api_key(settings: Settings, session_factory) -> None:  # type: ignore[no-untyped-def]
    secret = "sk-test-SHOULD-NOT-LEAK"
    configured = settings.model_copy(update={"llm_provider": "anthropic", "llm_api_key": SecretStr(secret)})
    with TestClient(create_app(configured, session_factory)) as c:
        body = c.get("/api/settings").json()
        assert body["llm_configured"] is True
        assert secret not in c.get("/api/settings").text
        assert secret not in c.get("/openapi.json").text


def test_model_info_without_trained_model(settings: Settings, session_factory) -> None:  # type: ignore[no-untyped-def]
    with TestClient(create_app(settings, session_factory)) as c:
        body = c.get("/api/model/info").json()
        assert body["scorer"] == "NullScorer" and body["trained"] is False and body["metrics"] is None


def test_unknown_route_uses_error_envelope(client: TestClient) -> None:
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"


def test_openapi_documents_required_endpoints(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/api/logs/upload", "/api/logs/files", "/api/logs/entries", "/api/dashboard/summary",
                 "/api/anomalies", "/api/anomalies/{anomaly_id}", "/api/anomalies/{anomaly_id}/explain",
                 "/api/errors/patterns", "/api/reports/export"):
        assert path in paths


def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    """Migrations on the test database (PostgreSQL in CI), or a fresh SQLite file locally."""
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'mig.db').as_posix()}"
    engine = create_engine(url)
    existing = MetaData()
    existing.reflect(engine)
    existing.drop_all(engine)  # start from an empty database, as a real deployment would
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.cmd_opts = type("Opts", (), {"x": [f"url={url}"]})()  # same as `alembic -x url=...`
    command.upgrade(cfg, "head")
    tables = set(inspect(engine).get_table_names())
    assert {"users", "log_files", "log_entries", "anomaly_reports", "error_patterns"} <= tables
    index_names = {i["name"] for i in inspect(engine).get_indexes("log_entries")}
    assert "ix_log_entries_anomaly_score" in index_names
    command.downgrade(cfg, "base")
    assert set(inspect(engine).get_table_names()) == {"alembic_version"}
    with engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE alembic_version")
    engine.dispose()
