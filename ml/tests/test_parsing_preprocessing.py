from __future__ import annotations

from datetime import datetime, timezone

import pytest

from logsense_ml.parsing import CSVFormatError, parse_csv, parse_lines, parse_timestamp
from logsense_ml.patterns import categorize, group_error_patterns
from logsense_ml.preprocessing import clean_records, normalize_level, normalize_service
from logsense_ml.templates import template_hash, to_template

UTC = timezone.utc


# ----------------------------------------------------------------- timestamps
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("2024-05-01 12:00:00", datetime(2024, 5, 1, 12, 0, tzinfo=UTC)),
        ("2024-05-01T12:00:00Z", datetime(2024, 5, 1, 12, 0, tzinfo=UTC)),
        ("2024-05-01 12:00:00,250", datetime(2024, 5, 1, 12, 0, 0, 250000, tzinfo=UTC)),
        ("2024-05-01T14:00:00+0200", datetime(2024, 5, 1, 12, 0, tzinfo=UTC)),
        (1714564800, datetime(2024, 5, 1, 12, 0, tzinfo=UTC)),
        (1714564800000, datetime(2024, 5, 1, 12, 0, tzinfo=UTC)),
        ("not a date", None),
        ("", None),
    ],
)
def test_parse_timestamp(raw: object, expected: datetime | None) -> None:
    assert parse_timestamp(raw) == expected


# ------------------------------------------------------------------- formats
def test_standard_formats() -> None:
    text = (
        "2024-05-01 12:00:00,123 ERROR [auth-service] Login failed for user=42\n"
        "2024-05-01T12:00:01Z [WARN] payment-service: retrying charge\n"
        "2024-05-01 12:00:02 [order-service] INFO order created id=9\n"
    )
    result = parse_lines(text)
    assert [r.level for r in result.records] == ["ERROR", "WARN", "INFO"]
    assert [r.service for r in result.records] == ["auth-service", "payment-service", "order-service"]
    assert result.records[0].message == "Login failed for user=42"
    assert result.records[1].message == "retrying charge"
    assert result.detected_format in {"standard", "svcfirst"}


def test_capitalised_word_is_not_taken_as_service() -> None:
    record = parse_lines("2024-05-01 12:00:00 ERROR Connection: refused by peer\n").records[0]
    assert record.service is None
    assert record.message == "Connection: refused by peer"


def test_json_lines() -> None:
    line = '{"time": "2024-05-01T12:00:00Z", "severity": "error", "app": "api", "msg": "boom", "status": 503, "duration_ms": 1200}'
    record = parse_lines(line).records[0]
    assert (record.level, record.service, record.message) == ("error", "api", "boom")
    assert record.http_status == 503
    assert record.latency_ms == 1200
    assert record.fmt == "json"


def test_access_log() -> None:
    line = '10.0.0.1 - - [01/May/2024:12:00:00 +0000] "GET /api/x HTTP/1.1" 502 120 "-" "curl/8" 0.350'
    record = parse_lines(line).records[0]
    assert record.http_status == 502
    assert record.level == "ERROR"
    assert record.latency_ms == pytest.approx(350.0)
    assert record.timestamp == datetime(2024, 5, 1, 12, 0, tzinfo=UTC)


def test_syslog_uses_reference_year() -> None:
    record = parse_lines("May  1 12:00:00 host1 sshd[311]: ERROR auth failure for root", reference_year=2023).records[0]
    assert record.timestamp == datetime(2023, 5, 1, 12, 0, tzinfo=UTC)
    assert record.service == "sshd"
    assert record.level == "ERROR"


def test_stack_trace_continuation_and_invalid_lines() -> None:
    text = (
        "2024-05-01 12:00:00 ERROR [api] Unhandled exception\n"
        "    at com.example.Handler.run(Handler.java:42)\n"
        "Caused by: java.lang.NullPointerException\n"
        "\n"
        "%%%%%%%%\n"
        "plain text line with WARNING inside\n"
    )
    result = parse_lines(text)
    assert len(result.records) == 2
    assert "Handler.java:42" in result.records[0].message
    assert "NullPointerException" in result.records[0].message
    assert result.invalid_count == 1  # the line with no alphanumerics
    assert result.records[1].level == "WARNING"
    assert result.records[1].fmt == "raw"


def test_extracts_status_and_latency_from_message() -> None:
    record = parse_lines("2024-05-01 12:00:00 INFO [gw] GET /x status=500 took 1.5s").records[0]
    assert record.http_status == 500
    assert record.latency_ms == pytest.approx(1500.0)


def test_exit_code_is_not_http_status() -> None:
    record = parse_lines("2024-05-01 12:00:00 ERROR [worker] process exited with code 137").records[0]
    assert record.http_status is None


# ----------------------------------------------------------------------- csv
def test_csv_alias_mapping() -> None:
    text = "Time,Severity,Component,Msg,status_code\n2024-05-01 12:00:00,warn,db,slow query,\n,,,,\n"
    result = parse_csv(text)
    assert len(result.records) == 1
    assert result.invalid_count == 1
    record = result.records[0]
    assert (record.level, record.service, record.message) == ("warn", "db", "slow query")


def test_csv_without_message_column() -> None:
    with pytest.raises(CSVFormatError):
        parse_csv("a,b\n1,2\n")


# ------------------------------------------------------------- normalisation
@pytest.mark.parametrize(
    "raw, level",
    [("warn", "WARNING"), ("Fatal", "CRITICAL"), ("err", "ERROR"), ("[INFO]", "INFO"),
     ("3", "ERROR"), ("trace", "DEBUG"), (None, "UNKNOWN"), ("banana", "UNKNOWN")],
)
def test_normalize_level(raw: str | None, level: str) -> None:
    assert normalize_level(raw) == level


def test_normalize_service() -> None:
    assert normalize_service("  Auth Service ") == "auth-service"
    assert normalize_service(None) == "unknown"
    assert normalize_service("***") == "unknown"


def test_clean_dedupes_and_fills_timestamps() -> None:
    text = (
        "untimed first line ERROR\n"
        "2024-05-01 12:00:00 INFO [api] started\n"
        "2024-05-01 12:00:00 INFO [api] started\n"  # exact duplicate
        "another untimed line\n"
        "2024-05-01 12:00:05 INFO [api] ok\n"
    )
    cleaned = clean_records(parse_lines(text).records)
    assert cleaned.duplicate_count == 1
    assert len(cleaned.records) == 4
    first, _, untimed, _ = cleaned.records
    assert first.timestamp == datetime(2024, 5, 1, 12, 0, tzinfo=UTC) and first.timestamp_inferred
    assert untimed.timestamp == datetime(2024, 5, 1, 12, 0, tzinfo=UTC) and untimed.timestamp_inferred
    assert cleaned.inferred_timestamp_count == 2
    assert all(r.service in {"api", "unknown"} for r in cleaned.records)


# ------------------------------------------------------------------ templates
def test_template_masks_variables() -> None:
    a = to_template("Timeout after 3000ms calling 10.0.0.5:5432 for user bob@x.io id=7f3e9a1c-1111-2222-3333-444455556666")
    b = to_template("Timeout after 120ms calling 10.0.0.9:5432 for user amy@y.org id=00000000-1111-2222-3333-444455556666")
    assert a == b
    assert "<IP>" in a and "<EMAIL>" in a and "<UUID>" in a and "<NUM>" in a
    assert template_hash(a) == template_hash(b)
    assert "s3cr3t" not in to_template("login with password=s3cr3t")


def test_template_masks_alphanumeric_ids() -> None:
    assert to_template("User u1234 logged in from client c42") == to_template("User u9 logged in from client c7")
    assert to_template("User u1234 logged in") == "User <ID> logged in"
    assert to_template("OutOfMemoryError: Java heap space") == "OutOfMemoryError: Java heap space"


# ------------------------------------------------------------------- patterns
@pytest.mark.parametrize(
    "message, level, status, category",
    [
        ("could not connect to database: connection refused", "ERROR", None, "DB_CONNECTION"),
        ("DB connection pool exhausted after 30s timeout", "ERROR", None, "DB_CONNECTION"),
        ("Authentication failed for user admin", "WARNING", None, "AUTH_FAILURE"),
        ("upstream request timed out", "ERROR", None, "TIMEOUT"),
        ("java.lang.OutOfMemoryError: Java heap space", "CRITICAL", None, "MEMORY"),
        ("GET /orders -> 500 Internal Server Error", "ERROR", 500, "HTTP_5XX"),
        ("GET /orders", "INFO", 503, "HTTP_5XX"),
        ("something odd happened", "ERROR", None, "OTHER"),
        ("user logged in", "INFO", None, None),
        ("request timed out but retried ok", "INFO", None, None),
    ],
)
def test_categorize(message: str, level: str, status: int | None, category: str | None) -> None:
    assert categorize(message, level, status) == category


def test_group_error_patterns() -> None:
    text = "\n".join(
        [f"2024-05-01 12:00:0{i} ERROR [db-proxy] connection refused to database at 10.0.0.{i}" for i in range(5)]
        + ["2024-05-01 12:00:09 ERROR [auth] invalid token for user 7"]
        + ["2024-05-01 12:00:09 INFO [auth] fine"]
    )
    groups = group_error_patterns(clean_records(parse_lines(text).records).records)
    assert [(g.category, g.occurrence_count) for g in groups] == [("DB_CONNECTION", 5), ("AUTH_FAILURE", 1)]
    assert groups[0].first_seen == datetime(2024, 5, 1, 12, 0, 0, tzinfo=UTC)
    assert groups[0].last_seen == datetime(2024, 5, 1, 12, 0, 4, tzinfo=UTC)
    assert groups[0].services == {"db-proxy"}
