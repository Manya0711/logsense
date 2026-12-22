"""Test fixtures.

By default tests run against a temporary SQLite database for speed. Set
TEST_DATABASE_URL to a PostgreSQL URL to run the same suite against Postgres
(this is what CI does).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from logsense_ml.preprocessing import CleanRecord
from logsense_ml.scoring import DetectionReason, ScoreResult
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.base import Base
from app.db.session import build_engine, build_session_factory
from app.main import create_app
import app.models  # noqa: F401

SAMPLE_LOG = """\
2024-05-01 10:00:00 INFO [api-gateway] GET /orders status=200 took 120ms
2024-05-01 10:00:01 INFO [api-gateway] GET /orders status=200 took 95ms
2024-05-01 10:00:01 INFO [api-gateway] GET /orders status=200 took 95ms
2024-05-01 10:00:02 WARN [auth-service] Login failed for user=alice invalid password
2024-05-01 10:00:03 ERROR [auth-service] Authentication failed for user=bob token expired
2024-05-01 10:00:04 ERROR [db-proxy] could not connect to database: connection refused
2024-05-01 10:00:05 ERROR [db-proxy] could not connect to database: connection refused
2024-05-01 10:00:06 CRITICAL [order-service] java.lang.OutOfMemoryError: Java heap space
    at com.example.OrderService.load(OrderService.java:88)
2024-05-01 10:00:07 ERROR [api-gateway] GET /checkout -> 500 Internal Server Error status=500
2024-05-01 10:05:00 ERROR [payment-service] upstream request timed out after 30000ms
2024-05-01 10:05:01 INFO [payment-service] payment ok =SUM(A1:A9)

%%%%%
2024-05-01 11:00:00 DEBUG [order-service] cache warm 100%_done
"""


class FakeScorer:
    """Deterministic stand-in for the ML model: ERROR/CRITICAL lines are anomalies."""

    model_version = "fake-v1"

    def score(self, records: list[CleanRecord]) -> ScoreResult:
        weight = {"CRITICAL": 0.9, "ERROR": 0.7}
        scores = [weight.get(r.level, 0.1) + i * 1e-4 for i, r in enumerate(records)]
        flags = [r.level in weight for r in records]
        ranked = sorted(scores)
        percentiles = [100.0 * (ranked.index(s) + 1) / len(scores) for s in scores]
        reasons = {
            i: [DetectionReason("severity", f"severity {records[i].level} is rare in this file")]
            for i, flagged in enumerate(flags) if flagged
        }
        return ScoreResult(scores, flags, percentiles, 0.5, self.model_version, reasons)


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"
    return Settings(
        database_url=url,
        environment="test",
        upload_dir=tmp_path / "uploads",
        model_dir=tmp_path / "models",
        max_upload_mb=1,
        llm_provider="none",  # never call a real LLM from tests, whatever the environment says
        _env_file=None,  # type: ignore[call-arg]
    )


@pytest.fixture()
def session_factory(settings: Settings) -> Iterator[sessionmaker[Session]]:
    engine = build_engine(settings.database_url)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield build_session_factory(engine)
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def client(settings: Settings, session_factory: sessionmaker[Session]) -> Iterator[TestClient]:
    app = create_app(settings, session_factory, FakeScorer())
    with TestClient(app) as test_client:
        yield test_client


def upload(client: TestClient, content: str | bytes, name: str = "app.log") -> dict:
    data = content.encode() if isinstance(content, str) else content
    response = client.post("/api/logs/upload", files={"file": (name, data, "text/plain")})
    assert response.status_code == 202, response.text
    return response.json()


@pytest.fixture()
def processed_file(client: TestClient) -> dict:
    """Upload SAMPLE_LOG; TestClient runs background tasks before returning."""
    created = upload(client, SAMPLE_LOG)
    file = client.get(f"/api/logs/files/{created['id']}").json()
    assert file["status"] == "completed", file
    return file
