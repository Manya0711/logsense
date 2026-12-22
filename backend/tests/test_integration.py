"""Cross-cutting integration tests: every supported format through the whole API,
consistency between pages that report the same numbers, and a full user lifecycle.

These run against SQLite by default and PostgreSQL when TEST_DATABASE_URL is set.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import upload

# The same six events, written in each supported format.
EVENTS = [
    ("2024-05-01T10:00:00Z", "INFO", "api-gateway", "GET /orders status=200 took 120ms"),
    ("2024-05-01T10:00:01Z", "INFO", "api-gateway", "GET /orders status=200 took 95ms"),
    ("2024-05-01T10:00:02Z", "WARN", "auth-service", "Login failed for user=alice invalid password"),
    ("2024-05-01T10:00:04Z", "ERROR", "db-proxy", "could not connect to database: connection refused"),
    ("2024-05-01T10:00:06Z", "CRITICAL", "order-service", "java.lang.OutOfMemoryError: Java heap space"),
    ("2024-05-01T10:05:00Z", "ERROR", "payment-service", "upstream request timed out after 30000ms"),
]


def as_standard() -> str:
    return "".join(f"{ts.replace('T', ' ').rstrip('Z')} {lvl} [{svc}] {msg}\n" for ts, lvl, svc, msg in EVENTS)


def as_json_lines() -> str:
    return "".join(json.dumps({"timestamp": ts, "level": lvl, "service": svc, "message": msg}) + "\n"
                   for ts, lvl, svc, msg in EVENTS)


def as_csv() -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["time", "severity", "app", "msg"])  # aliases, not the canonical names
    writer.writerows([ts, lvl, svc, msg] for ts, lvl, svc, msg in EVENTS)
    return out.getvalue()


FORMATS = {
    "standard": ("app.log", as_standard),
    "json": ("app.log", as_json_lines),
    "csv": ("app.csv", as_csv),
}


def _all(client: TestClient, path: str, **params: Any) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        body = client.get(path, params={**params, "page": page, "page_size": 200}).json()
        items += body["items"]
        if page >= body["pages"]:
            return items
        page += 1


@pytest.mark.parametrize("fmt", FORMATS)
def test_each_format_parses_to_the_same_entries(client: TestClient, fmt: str) -> None:
    name, render = FORMATS[fmt]
    created = upload(client, render(), name)
    file = client.get(f"/api/logs/files/{created['id']}").json()
    assert file["status"] == "completed", file
    assert file["parsed_count"] == len(EVENTS) and file["invalid_count"] == 0

    entries = _all(client, "/api/logs/entries", file_id=file["id"], sort="time_asc")
    got = [(e["level"], e["service"], e["message"]) for e in entries]
    expected = [("WARNING" if lvl == "WARN" else lvl, svc, msg) for _, lvl, svc, msg in EVENTS]
    assert got == expected
    assert [e["timestamp"][:19] for e in entries] == [ts[:19] for ts, *_ in EVENTS]
    categories = {e["message"]: e["error_category"] for e in entries}
    assert categories[EVENTS[3][3]] == "DB_CONNECTION"
    assert categories[EVENTS[4][3]] == "MEMORY"
    assert categories[EVENTS[5][3]] == "TIMEOUT"
    assert categories[EVENTS[0][3]] is None


def test_syslog_and_access_formats(client: TestClient) -> None:
    syslog = (
        "May  1 10:00:00 web01 sshd[812]: Failed password for root from 10.0.0.5 port 22 ssh2\n"
        "May  1 10:00:03 web01 nginx[90]: worker process started\n"
    )
    access = (
        '10.0.0.1 - - [01/May/2024:10:00:00 +0000] "GET /orders HTTP/1.1" 200 512 "-" "curl"\n'
        '10.0.0.2 - - [01/May/2024:10:00:01 +0000] "POST /checkout HTTP/1.1" 503 0 "-" "curl"\n'
    )
    for content in (syslog, access):
        created = upload(client, content)
        file = client.get(f"/api/logs/files/{created['id']}").json()
        assert file["status"] == "completed" and file["parsed_count"] == 2, file
    entries = _all(client, "/api/logs/entries")
    services = {e["service"] for e in entries}
    assert {"sshd", "nginx"} <= services
    statuses = {e["http_status"] for e in entries if e["http_status"]}
    assert {200, 503} <= statuses


def test_numbers_agree_across_pages(client: TestClient) -> None:
    """Every page that reports a count must derive it from the same rows."""
    for fmt in FORMATS:
        name, render = FORMATS[fmt]
        upload(client, render(), name)
    entries = _all(client, "/api/logs/entries")
    files = _all(client, "/api/logs/files")
    anomalies = _all(client, "/api/anomalies")
    patterns = _all(client, "/api/errors/patterns")
    categories = client.get("/api/errors/categories").json()
    kpis = client.get("/api/dashboard/summary").json()["kpis"]

    flagged = [e for e in entries if e["is_anomaly"]]
    errored = [e for e in entries if e["error_category"]]
    assert kpis["total_logs"] == len(entries) == sum(f["parsed_count"] for f in files)
    assert kpis["anomalies"] == len(flagged) == len(anomalies) == sum(f["anomaly_count"] for f in files)
    assert kpis["normal_events"] == len(entries) - len(flagged)
    assert kpis["files_processed"] == len(files) == 3
    assert kpis["anomaly_percentage"] == pytest.approx(100 * len(flagged) / len(entries), abs=0.01)
    assert sum(p["occurrence_count"] for p in patterns) == len(errored)
    assert sum(c["occurrences"] for c in categories) == len(errored)
    assert {a["log_entry_id"] for a in anomalies} == {e["id"] for e in flagged}

    # Reports carry the same rows as the API.
    report = client.get("/api/reports/export", params={"type": "anomalies", "format": "csv"})
    rows = list(csv.DictReader(io.StringIO(report.text)))
    assert len(rows) == len(anomalies)
    errors_report = client.get("/api/reports/export", params={"type": "errors", "format": "csv"})
    assert len(list(csv.DictReader(io.StringIO(errors_report.text)))) == len(patterns)

    # File scope narrows every view to the same subset.
    fid = files[0]["id"]
    scoped = client.get("/api/dashboard/summary", params={"file_id": fid}).json()["kpis"]
    assert scoped["total_logs"] == files[0]["parsed_count"]
    assert scoped["anomalies"] == client.get("/api/anomalies", params={"file_id": fid}).json()["total"]


def test_full_lifecycle(client: TestClient) -> None:
    """Upload -> browse -> investigate -> triage -> export -> delete."""
    created = upload(client, as_standard())
    fid = created["id"]

    anomalies = _all(client, "/api/anomalies", file_id=fid, sort="score_desc")
    assert anomalies, "ERROR/CRITICAL lines are flagged by the fake scorer"
    scores = [a["anomaly_score"] for a in anomalies]
    assert scores == sorted(scores, reverse=True)
    top = anomalies[0]

    detail = client.get(f"/api/anomalies/{top['id']}", params={"context_minutes": 10}).json()
    assert detail["status"] == "open"
    assert detail["entry"]["id"] == top["log_entry_id"]
    explanation = client.post(f"/api/anomalies/{top['id']}/explain").json()
    assert explanation["explanation"]["observed_facts"]

    for status in ("acknowledged", "resolved"):
        r = client.patch(f"/api/anomalies/{top['id']}", json={"status": status})
        assert r.status_code == 200 and r.json()["status"] == status
    assert client.patch(f"/api/anomalies/{top['id']}", json={"status": "bogus"}).status_code == 422
    resolved = client.get("/api/anomalies", params={"status": "resolved"}).json()
    assert [a["id"] for a in resolved["items"]] == [top["id"]]
    still_open = client.get("/api/anomalies", params={"status": "open", "file_id": fid}).json()["total"]
    assert still_open == len(anomalies) - 1

    pdf = client.get("/api/reports/export", params={"type": "summary", "format": "pdf", "file_id": fid})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    assert client.delete(f"/api/logs/files/{fid}").status_code == 204
    assert client.get(f"/api/anomalies/{top['id']}").status_code == 404
    assert client.get("/api/anomalies").json()["total"] == 0
    assert client.get("/api/errors/patterns").json()["total"] == 0
    kpis = client.get("/api/dashboard/summary").json()["kpis"]
    assert kpis["total_logs"] == 0 and kpis["anomalies"] == 0
