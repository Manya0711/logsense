from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import SAMPLE_LOG, upload


def test_upload_processes_file(client: TestClient, processed_file: dict) -> None:
    f = processed_file
    assert f["original_filename"] == "app.log"
    assert f["file_format"] == "log"
    assert f["duplicate_count"] == 1
    assert f["invalid_count"] == 1          # the "%%%%%" line
    assert f["parsed_count"] == 11          # 14 non-blank lines - 1 dup - 1 invalid - 1 stack continuation
    assert f["error_count"] == 6            # 5 ERROR + 1 CRITICAL
    assert f["anomaly_count"] == 6          # FakeScorer flags ERROR/CRITICAL
    assert f["model_version"] == "fake-v1"
    assert f["processed_at"] is not None


def test_upload_rejects_bad_extension(client: TestClient) -> None:
    r = client.post("/api/logs/upload", files={"file": ("evil.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "unsupported_media_type"


def test_upload_rejects_empty_binary_and_large(client: TestClient) -> None:
    assert client.post("/api/logs/upload", files={"file": ("a.log", b"", "text/plain")}).status_code == 422
    assert client.post("/api/logs/upload", files={"file": ("a.log", b"ab\x00cd", "text/plain")}).status_code == 415
    big = b"2024-05-01 10:00:00 INFO [x] y\n" * 40_000  # > 1 MB test limit
    r = client.post("/api/logs/upload", files={"file": ("a.log", big, "text/plain")})
    assert r.status_code == 413
    assert client.get("/api/logs/files").json()["total"] == 0


def test_upload_strips_client_path(client: TestClient) -> None:
    created = upload(client, SAMPLE_LOG, name="../../etc/app.log")
    assert created["original_filename"] == "app.log"


def test_csv_upload_and_failure_recorded(client: TestClient) -> None:
    ok = upload(client, "timestamp,level,service,message\n2024-05-01 10:00:00,error,db,could not connect to database\n", "a.csv")
    assert client.get(f"/api/logs/files/{ok['id']}").json()["status"] == "completed"

    bad = upload(client, "a,b\n1,2\n", "b.csv")
    body = client.get(f"/api/logs/files/{bad['id']}").json()
    assert body["status"] == "failed"
    assert "message column" in body["error_message"]


def test_file_with_no_valid_entries_fails_cleanly(client: TestClient) -> None:
    created = upload(client, "%%%\n----\n")
    body = client.get(f"/api/logs/files/{created['id']}").json()
    assert body["status"] == "failed"
    assert body["error_message"] == "No valid log entries were found in the file."


def test_list_files_pagination(client: TestClient) -> None:
    for i in range(3):
        upload(client, SAMPLE_LOG, f"f{i}.log")
    page = client.get("/api/logs/files", params={"page": 2, "page_size": 2}).json()
    assert page["total"] == 3 and page["pages"] == 2 and len(page["items"]) == 1
    assert page["items"][0]["original_filename"] == "f0.log"  # newest first
    assert client.get("/api/logs/files", params={"page_size": 500}).status_code == 422
    assert client.get("/api/logs/files", params={"status": "failed"}).json()["total"] == 0


def test_entries_filters(client: TestClient, processed_file: dict) -> None:
    fid = processed_file["id"]
    get = lambda **p: client.get("/api/logs/entries", params={"file_id": fid, **p}).json()  # noqa: E731

    assert get()["total"] == 11
    assert get(level=["ERROR", "CRITICAL"])["total"] == 6
    assert get(service="db-proxy")["total"] == 2
    assert get(search="TIMED OUT")["total"] == 1
    assert get(search="100%_")["total"] == 1          # wildcards are literal
    assert get(search="%")["total"] == 1
    assert get(is_anomaly=True)["total"] == 6
    assert get(start="2024-05-01T10:05:00Z")["total"] == 3
    top = get(sort="score_desc", page_size=1)["items"][0]
    assert top["level"] == "CRITICAL"
    assert "OrderService.java:88" in top["message"]   # stack trace attached


def test_entries_validation(client: TestClient, processed_file: dict) -> None:
    r = client.get("/api/logs/entries", params={"start": "2024-05-02T00:00:00Z", "end": "2024-05-01T00:00:00Z"})
    assert r.status_code == 422
    assert client.get("/api/logs/entries", params={"level": "LOUD"}).status_code == 422
    assert client.get("/api/logs/entries", params={"file_id": 999}).status_code == 404
    assert client.get("/api/logs/entries", params={"sort": "random"}).status_code == 422


def test_entry_detail_and_services(client: TestClient, processed_file: dict) -> None:
    entries = client.get("/api/logs/entries", params={"page_size": 1}).json()["items"]
    detail = client.get(f"/api/logs/entries/{entries[0]['id']}").json()
    assert detail["raw_line"].startswith("2024-05-01 10:00:00")
    assert "<NUM>" in detail["template"]
    assert client.get("/api/logs/entries/999999").status_code == 404
    services = client.get("/api/logs/services").json()
    assert services == sorted(["api-gateway", "auth-service", "db-proxy", "order-service", "payment-service"])


def test_delete_file_cascades(client: TestClient, processed_file: dict, settings) -> None:  # type: ignore[no-untyped-def]
    fid = processed_file["id"]
    assert client.delete(f"/api/logs/files/{fid}").status_code == 204
    assert client.get(f"/api/logs/files/{fid}").status_code == 404
    assert client.get("/api/logs/entries").json()["total"] == 0
    assert client.get("/api/anomalies").json()["total"] == 0
    assert client.get("/api/errors/patterns").json()["total"] == 0
    assert list(settings.upload_dir.iterdir()) == []


def test_interrupted_files_are_failed_on_startup(client: TestClient, session_factory) -> None:  # type: ignore[no-untyped-def]
    from app.models import FileStatus, LogFile
    from app.services.ingestion import INTERRUPTED_MESSAGE, fail_interrupted_files

    done = upload(client, "2024-05-01 10:00:00 INFO [a] ok\n")
    with session_factory() as session:
        owner = session.get(LogFile, done["id"]).user_id
        stuck = LogFile(user_id=owner, original_filename="x.log", stored_path="x", file_format="log",
                        size_bytes=1, status=FileStatus.PROCESSING)
        session.add(stuck)
        session.commit()
        stuck_id = stuck.id
        assert fail_interrupted_files(session) == 1
    body = client.get(f"/api/logs/files/{stuck_id}").json()
    assert body["status"] == "failed" and body["error_message"] == INTERRUPTED_MESSAGE
    assert client.get(f"/api/logs/files/{done['id']}").json()["status"] == "completed"
