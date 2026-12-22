"""Edge cases and hostile input: encodings, odd lines, injection attempts, limits."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.main import create_app
from tests.conftest import FakeScorer, upload


def _file(client: TestClient, content: str | bytes, name: str = "app.log") -> dict:
    created = upload(client, content, name)
    return client.get(f"/api/logs/files/{created['id']}").json()


def _messages(client: TestClient, file_id: int) -> list[str]:
    items = client.get("/api/logs/entries", params={"file_id": file_id, "sort": "line_asc", "page_size": 200}).json()
    return [e["message"] for e in items["items"]]


# --------------------------------------------------------------------------- encodings and odd lines


def test_bom_crlf_and_unicode(client: TestClient) -> None:
    text = ("\ufeff2024-05-01 10:00:00 INFO [api] café ✓ 注文 ok\r\n"
            "2024-05-01 10:00:01 ERROR [api] 😱 upstream request timed out after 30000ms\r\n")
    f = _file(client, text.encode("utf-8"))
    assert f["status"] == "completed" and f["parsed_count"] == 2
    msgs = _messages(client, f["id"])
    assert msgs[0] == "café ✓ 注文 ok"
    assert not any("\r" in m or "\ufeff" in m for m in msgs)


def test_non_utf8_bytes_do_not_fail_the_file(client: TestClient) -> None:
    content = "2024-05-01 10:00:00 INFO [api] naïve résumé\n".encode("latin-1")
    f = _file(client, content)
    assert f["status"] == "completed" and f["parsed_count"] == 1


def test_blank_and_very_long_lines(client: TestClient) -> None:
    long_msg = "x" * 50_000
    text = f"\n   \n2024-05-01 10:00:00 INFO [api] {long_msg}\n\n2024-05-01 10:00:01 INFO [api] short\n"
    f = _file(client, text)
    assert f["status"] == "completed" and f["parsed_count"] == 2
    assert all(len(m) <= 50_000 for m in _messages(client, f["id"]))


def test_timezone_offsets_are_normalised_to_utc(client: TestClient) -> None:
    lines = [json.dumps({"timestamp": "2024-05-01T15:30:00+05:30", "level": "INFO", "service": "a", "message": "ist"}),
             json.dumps({"timestamp": "2024-05-01T10:00:00Z", "level": "INFO", "service": "a", "message": "utc"})]
    f = _file(client, "\n".join(lines) + "\n")
    items = client.get("/api/logs/entries", params={"file_id": f["id"], "sort": "line_asc"}).json()["items"]
    assert [i["timestamp"][:19] for i in items] == ["2024-05-01T10:00:00", "2024-05-01T10:00:00"]


def test_lines_without_timestamps_keep_order(client: TestClient) -> None:
    f = _file(client, "ERROR something broke\nINFO recovered\nplain line with no level\n")
    assert f["status"] == "completed" and f["parsed_count"] == 3
    items = client.get("/api/logs/entries", params={"file_id": f["id"], "sort": "line_asc"}).json()["items"]
    assert [i["level"] for i in items] == ["ERROR", "INFO", "UNKNOWN"]
    assert all(i["timestamp_inferred"] or i["timestamp"] is None for i in items)


def test_exact_duplicates_are_counted(client: TestClient) -> None:
    line = "2024-05-01 10:00:00 INFO [api] same\n"
    f = _file(client, line * 5)
    assert f["parsed_count"] + f["duplicate_count"] == 5 and f["duplicate_count"] >= 1


# --------------------------------------------------------------------------- hostile input


INJECTIONS = ["' OR 1=1 --", "\"; DROP TABLE log_entries; --", "%%%", "_x_", "\\", "' UNION SELECT * FROM users --"]


@pytest.mark.parametrize("term", INJECTIONS)
def test_search_is_parameterised_and_literal(client: TestClient, processed_file: dict, term: str) -> None:
    for path in ("/api/logs/entries", "/api/anomalies", "/api/errors/patterns"):
        r = client.get(path, params={"search": term})
        assert r.status_code == 200, (path, r.text)
        assert r.json()["total"] == 0, (path, term)  # wildcards are matched literally
    assert client.get("/api/logs/entries").json()["total"] == processed_file["parsed_count"]


def test_like_wildcards_match_literally(client: TestClient) -> None:
    f = _file(client, "2024-05-01 10:00:00 INFO [api] cache 100%_done\n2024-05-01 10:00:01 INFO [api] cache 1000 done\n")
    r = client.get("/api/logs/entries", params={"file_id": f["id"], "search": "100%_"}).json()
    assert [i["message"] for i in r["items"]] == ["cache 100%_done"]


def test_markup_is_stored_verbatim_not_interpreted(client: TestClient) -> None:
    payload = '<script>alert(1)</script><img src=x onerror=alert(2)>'
    f = _file(client, f"2024-05-01 10:00:00 ERROR [web] {payload}\n")
    r = client.get("/api/logs/entries", params={"file_id": f["id"]})
    assert r.headers["content-type"].startswith("application/json")
    assert r.json()["items"][0]["message"] == payload  # React renders it as text


@pytest.mark.parametrize("name", ["../../etc/passwd.log", "..\\..\\windows\\win.ini.log", "/abs/path/x.log", "a\x00b.log"])
def test_upload_filenames_cannot_escape(client: TestClient, settings: Settings, name: str) -> None:
    r = client.post("/api/logs/upload", files={"file": (name, b"2024-05-01 10:00:00 INFO [a] x\n", "text/plain")})
    assert r.status_code in (202, 400, 422), r.text
    if r.status_code == 202:
        stored = r.json()["original_filename"]
        assert "/" not in stored and "\\" not in stored and ".." not in stored.replace("...", "")
        for path in settings.upload_dir.rglob("*"):
            assert settings.upload_dir.resolve() in path.resolve().parents


def test_binary_disguised_as_log_is_rejected(client: TestClient) -> None:
    png = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4
    r = client.post("/api/logs/upload", files={"file": ("image.log", png, "text/plain")})
    assert r.status_code in (400, 415, 422)
    assert r.json()["error"]["code"]


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/api/logs/entries", {"page_size": 201}),
        ("/api/logs/entries", {"page": 0}),
        ("/api/logs/entries", {"sort": "id; drop"}),
        ("/api/logs/entries", {"level": "SEVERE"}),
        ("/api/logs/entries", {"start": "not-a-date"}),
        ("/api/anomalies", {"min_score": "abc"}),
        ("/api/anomalies/1", {"context_minutes": 9999}),
        ("/api/reports/export", {"type": "everything", "format": "csv"}),
        ("/api/reports/export", {"type": "anomalies", "format": "xlsx"}),
    ],
)
def test_invalid_parameters_use_error_envelope(client: TestClient, path: str, params: dict) -> None:
    r = client.get(path, params=params)
    assert r.status_code == 422, (path, r.status_code, r.text)
    body = r.json()
    assert body["error"]["code"] and body["error"]["message"]


def test_unexpected_errors_do_not_leak_internals(
    settings: Settings, session_factory: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.api.routes import dashboard

    def boom(*_: object, **__: object) -> None:
        raise RuntimeError("secret internal detail: postgresql://admin:pw@db")

    monkeypatch.setattr(dashboard, "build_summary", boom)
    with TestClient(create_app(settings, session_factory, FakeScorer()), raise_server_exceptions=False) as c:
        r = c.get("/api/dashboard/summary")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "secret" not in r.text and "Traceback" not in r.text


def test_cors_only_allows_configured_origins(settings: Settings, session_factory: sessionmaker[Session]) -> None:
    s = settings.model_copy(update={"cors_origins": ["http://localhost:5173"]})
    with TestClient(create_app(s, session_factory, FakeScorer())) as c:
        ok = c.get("/api/health", headers={"Origin": "http://localhost:5173"})
        bad = c.get("/api/health", headers={"Origin": "https://evil.example"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5173"
    assert "access-control-allow-origin" not in bad.headers
