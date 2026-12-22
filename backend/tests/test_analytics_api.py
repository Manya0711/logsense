from __future__ import annotations

import csv
import io

from fastapi.testclient import TestClient


def test_dashboard_empty(client: TestClient) -> None:
    body = client.get("/api/dashboard/summary").json()
    assert body["kpis"]["total_logs"] == 0
    assert body["kpis"]["anomaly_percentage"] == 0.0
    assert body["volume_over_time"] == []


def test_dashboard_summary_matches_data(client: TestClient, processed_file: dict) -> None:
    body = client.get("/api/dashboard/summary").json()
    k = body["kpis"]
    assert k == {
        "files_processed": 1, "total_logs": 11, "normal_events": 5, "anomalies": 6,
        "error_count": 5, "critical_count": 1, "warning_count": 1,
        "anomaly_percentage": round(6 / 11 * 100, 2),
    }
    assert body["bucket"] == "minute"  # one-hour span
    assert sum(b["total"] for b in body["volume_over_time"]) == 11
    assert sum(b["anomalies"] for b in body["volume_over_time"]) == 6
    assert body["volume_over_time"][0]["bucket"].startswith("2024-05-01T10:00:00")
    severity = {row["level"]: row["count"] for row in body["severity_distribution"]}
    assert severity == {"INFO": 3, "WARNING": 1, "ERROR": 5, "CRITICAL": 1, "DEBUG": 1}
    services = {s["service"]: s for s in body["service_distribution"]}
    assert services["db-proxy"]["anomalies"] == 2
    top = body["top_errors"][0]
    assert top["category"] == "DB_CONNECTION" and top["count"] == 2
    assert body["model_version"] == "fake-v1"


def test_dashboard_time_filter_and_bucket(client: TestClient, processed_file: dict) -> None:
    body = client.get("/api/dashboard/summary", params={"start": "2024-05-01T10:05:00Z", "bucket": "hour"}).json()
    assert body["kpis"]["total_logs"] == 3
    assert body["bucket"] == "hour"
    assert [b["total"] for b in body["volume_over_time"]] == [2, 1]
    assert client.get("/api/dashboard/summary", params={"file_id": 42}).status_code == 404


def test_anomalies_list_sort_filter(client: TestClient, processed_file: dict) -> None:
    page = client.get("/api/anomalies").json()
    assert page["total"] == 6
    scores = [a["anomaly_score"] for a in page["items"]]
    assert scores == sorted(scores, reverse=True)
    assert page["items"][0]["level"] == "CRITICAL"
    assert page["items"][0]["top_reason"].startswith("severity CRITICAL")
    assert page["items"][0]["potential_impact"].startswith("High:")

    by_service = client.get("/api/anomalies", params={"service": "db-proxy"}).json()
    assert by_service["total"] == 2
    by_cat = client.get("/api/anomalies", params={"category": ["MEMORY", "TIMEOUT"]}).json()
    assert by_cat["total"] == 2
    assert client.get("/api/anomalies", params={"search": "heap"}).json()["total"] == 1
    assert client.get("/api/anomalies", params={"min_score": 0.85}).json()["total"] == 1
    asc = client.get("/api/anomalies", params={"sort": "time_asc"}).json()["items"]
    assert asc[0]["message"].startswith("Authentication failed")


def test_anomaly_detail_status_and_explain(client: TestClient, processed_file: dict) -> None:
    db_anomaly = client.get("/api/anomalies", params={"service": "db-proxy", "sort": "time_asc"}).json()["items"][0]
    detail = client.get(f"/api/anomalies/{db_anomaly['id']}").json()
    assert detail["file_name"] == "app.log"
    assert detail["related"]["same_template_count"] == 2
    assert detail["related"]["same_service_error_count"] == 1
    assert len(detail["related"]["same_service_events"]) == 1
    assert detail["explanation"] is None

    patched = client.patch(f"/api/anomalies/{db_anomaly['id']}", json={"status": "acknowledged"})
    assert patched.status_code == 200 and patched.json()["status"] == "acknowledged"
    assert client.patch(f"/api/anomalies/{db_anomaly['id']}", json={"status": "nope"}).status_code == 422

    first = client.post(f"/api/anomalies/{db_anomaly['id']}/explain").json()
    assert first["source"] == "rule_based" and first["cached"] is False
    exp = first["explanation"]
    assert any("could not connect to database" in fact for fact in exp["observed_facts"])
    assert "not probabilities" in " ".join(exp["observed_facts"])
    assert exp["possible_causes"] and exp["troubleshooting_steps"]
    assert "hypotheses" in exp["limitations"]
    assert exp["what_happened"].startswith("Database connectivity failure")

    second = client.post(f"/api/anomalies/{db_anomaly['id']}/explain").json()
    assert second["cached"] is True and second["explanation"] == exp
    refreshed = client.post(f"/api/anomalies/{db_anomaly['id']}/explain", params={"force_refresh": True}).json()
    assert refreshed["cached"] is False
    assert client.get(f"/api/anomalies/{db_anomaly['id']}").json()["explanation"]["cached"] is True


def test_anomaly_not_found(client: TestClient) -> None:
    for r in (client.get("/api/anomalies/123"), client.post("/api/anomalies/123/explain")):
        assert r.status_code == 404
        assert r.json() == {"error": {"code": "not_found", "message": "Anomaly 123 not found.", "details": None}}


def test_error_patterns(client: TestClient, processed_file: dict) -> None:
    page = client.get("/api/errors/patterns").json()
    by_cat = {}
    for p in page["items"]:
        by_cat.setdefault(p["category"], 0)
        by_cat[p["category"]] += p["occurrence_count"]
    assert by_cat == {"DB_CONNECTION": 2, "AUTH_FAILURE": 2, "MEMORY": 1, "HTTP_5XX": 1, "TIMEOUT": 1}
    top = page["items"][0]
    assert top["category"] == "DB_CONNECTION" and top["services"] == ["db-proxy"]
    assert top["first_seen"].startswith("2024-05-01T10:00:04")
    assert client.get("/api/errors/patterns", params={"category": "MEMORY"}).json()["total"] == 1
    cats = client.get("/api/errors/categories").json()
    assert {c["category"]: c["occurrences"] for c in cats}["AUTH_FAILURE"] == 2


def test_reports_csv(client: TestClient, processed_file: dict) -> None:
    r = client.get("/api/reports/export", params={"type": "anomalies", "format": "csv"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert "attachment" in r.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0][0] == "anomaly_id" and len(rows) == 7

    errors = client.get("/api/reports/export", params={"type": "errors"}).content.decode("utf-8-sig")
    assert "DB_CONNECTION" in errors
    summary = client.get("/api/reports/export", params={"type": "summary"}).content.decode("utf-8-sig")
    assert "total_logs,11" in summary


def test_csv_formula_injection_is_neutralised(client: TestClient) -> None:
    from tests.conftest import upload
    upload(client, "2024-05-01 10:00:00 ERROR [x] =HYPERLINK(\"http://evil\")\n")
    text = client.get("/api/reports/export", params={"type": "anomalies"}).content.decode("utf-8-sig")
    assert "'=HYPERLINK" in text


def test_reports_pdf(client: TestClient, processed_file: dict) -> None:
    for report_type in ("anomalies", "errors", "summary"):
        r = client.get("/api/reports/export", params={"type": report_type, "format": "pdf", "file_id": processed_file["id"]})
        assert r.status_code == 200
        assert r.headers["content-type"] == "application/pdf"
        assert r.content.startswith(b"%PDF")
    assert client.get("/api/reports/export", params={"format": "docx"}).status_code == 422
    assert client.get("/api/reports/export", params={"file_id": 77}).status_code == 404
