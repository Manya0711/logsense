"""Single-service deployment: the API serving the web UI, demo seeding, host URLs."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from app.models import FileStatus, LogFile
from app.services.demo import register_demo_seed, seed_demo_data
from tests.conftest import SAMPLE_LOG, FakeScorer


@pytest.fixture()
def web_dir(tmp_path: Path) -> Path:
    root = tmp_path / "web"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>LogSense</title>", encoding="utf-8")
    (root / "assets" / "app-abc123.js").write_text("console.log('x')" * 200, encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside the web root", encoding="utf-8")
    return root


@pytest.fixture()
def web_client(settings: Settings, session_factory: sessionmaker[Session], web_dir: Path):
    app = create_app(settings.model_copy(update={"static_dir": web_dir}), session_factory, FakeScorer())
    with TestClient(app) as client:
        yield client


def test_root_and_client_routes_serve_the_spa_shell(web_client: TestClient) -> None:
    for path in ("/", "/anomalies/42", "/settings"):
        response = web_client.get(path)
        assert response.status_code == 200, path
        assert "<title>LogSense</title>" in response.text
        assert response.headers["cache-control"] == "no-cache"
        assert "default-src 'self'" in response.headers["content-security-policy"]
        assert response.headers["x-frame-options"] == "DENY"


def test_assets_are_cached_and_compressed(web_client: TestClient) -> None:
    response = web_client.get("/assets/app-abc123.js", headers={"Accept-Encoding": "gzip"})
    assert response.status_code == 200
    assert "immutable" in response.headers["cache-control"]
    assert response.headers.get("content-encoding") == "gzip"
    assert web_client.get("/assets/missing.js").status_code == 404


def test_api_keeps_json_errors_and_security_headers(web_client: TestClient) -> None:
    assert web_client.get("/api/health").json()["status"] == "ok"
    missing = web_client.get("/api/no-such-endpoint")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"
    assert missing.headers["x-content-type-options"] == "nosniff"
    assert web_client.get("/docs").status_code == 200  # docs still reachable, no UI CSP
    assert "content-security-policy" not in web_client.get("/docs").headers


def test_files_outside_the_web_root_are_never_served(web_client: TestClient) -> None:
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/..%2f..%2fsecret.txt"):
        response = web_client.get(path)
        assert "outside the web root" not in response.text, path


def test_without_static_dir_the_root_is_not_served(client: TestClient) -> None:
    assert client.get("/").status_code == 404


def test_missing_index_html_disables_the_ui(
    settings: Settings, session_factory: sessionmaker[Session], tmp_path: Path
) -> None:
    app = create_app(settings.model_copy(update={"static_dir": tmp_path / "empty"}), session_factory, FakeScorer())
    with TestClient(app) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").status_code == 200


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("postgres://u:p@h:5432/db", "postgresql+psycopg://u:p@h:5432/db"),
        ("postgresql://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
        ("sqlite:///x.db", "sqlite:///x.db"),
    ],
)
def test_host_database_urls_use_psycopg(given: str, expected: str) -> None:
    settings = Settings(database_url=given, _env_file=None)  # type: ignore[call-arg]
    assert settings.database_url == expected


def test_blank_paths_mean_unset() -> None:
    settings = Settings(database_url="sqlite://", static_dir="", demo_seed_file=" ", _env_file=None)  # type: ignore[call-arg]
    assert settings.static_dir is None
    assert settings.demo_seed_file is None


# --------------------------------------------------------------------------- demo seeding
@pytest.fixture()
def seed_settings(settings: Settings, tmp_path: Path) -> Settings:
    seed = tmp_path / "sample_app.log"
    seed.write_text(SAMPLE_LOG, encoding="utf-8")
    return settings.model_copy(update={"demo_seed_file": seed})


def _files(factory: sessionmaker[Session]) -> list[LogFile]:
    with factory() as session:
        return list(session.scalars(select(LogFile).order_by(LogFile.id)))


def test_seed_loads_once_into_an_empty_database(
    seed_settings: Settings, session_factory: sessionmaker[Session]
) -> None:
    seed_demo_data(session_factory, FakeScorer(), seed_settings)
    files = _files(session_factory)
    assert [(f.original_filename, f.status) for f in files] == [("sample_app.log", FileStatus.COMPLETED)]
    assert files[0].parsed_count > 0
    assert Path(files[0].stored_path).parent == seed_settings.upload_dir

    seed_demo_data(session_factory, FakeScorer(), seed_settings)  # a restart: nothing new
    assert len(_files(session_factory)) == 1


def test_seed_skips_a_database_that_already_has_data(
    seed_settings: Settings, session_factory: sessionmaker[Session], client: TestClient
) -> None:
    client.post("/api/logs/upload", files={"file": ("mine.log", SAMPLE_LOG.encode(), "text/plain")})
    assert register_demo_seed(session_factory, seed_settings) is None


def test_seed_retries_after_a_failed_attempt(
    seed_settings: Settings, session_factory: sessionmaker[Session]
) -> None:
    file_id = register_demo_seed(session_factory, seed_settings)
    assert file_id is not None
    with session_factory() as session:
        session.get(LogFile, file_id).status = FileStatus.FAILED  # type: ignore[union-attr]
        session.commit()
    assert register_demo_seed(session_factory, seed_settings) is not None


def test_missing_seed_file_is_skipped(settings: Settings, session_factory: sessionmaker[Session], tmp_path: Path) -> None:
    gone = settings.model_copy(update={"demo_seed_file": tmp_path / "nope.log"})
    assert register_demo_seed(session_factory, gone) is None
    assert _files(session_factory) == []


def test_app_start_runs_the_seed_in_the_background(
    seed_settings: Settings, session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[Settings] = []
    monkeypatch.setattr("app.main.start_demo_seeding", lambda factory, scorer, s: started.append(s))
    with TestClient(create_app(seed_settings, session_factory, FakeScorer())) as client:
        assert client.get("/api/health").status_code == 200
    assert started == [seed_settings]
