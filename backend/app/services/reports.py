"""CSV and PDF report generation from live database data."""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Literal
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.db.base import utcnow
from app.repositories.anomalies import AnomalyFilters, list_anomalies
from app.repositories.logs import get_log_file
from app.repositories.patterns import list_patterns
from app.schemas.dashboard import DashboardSummary
from app.services.dashboard import build_summary

ReportType = Literal["anomalies", "errors", "summary"]
ReportFormat = Literal["csv", "pdf"]

MAX_EXPORT_ROWS = 50_000
MAX_PDF_ROWS = 300
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _cell(value: object) -> str:
    """Stringify for CSV, neutralising spreadsheet formula injection."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, float):
        return f"{value:.6g}"
    text = str(value)
    return "'" + text if text.startswith(_FORMULA_PREFIXES) else text


def _csv_bytes(header: Sequence[str], rows: Iterable[Sequence[object]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    for row in rows:
        writer.writerow([_cell(v) for v in row])
    return buffer.getvalue().encode("utf-8-sig")  # BOM so Excel detects UTF-8


# --------------------------------------------------------------------------- #
# Row collection
# --------------------------------------------------------------------------- #
ANOMALY_HEADER = (
    "anomaly_id", "file_id", "timestamp", "level", "service", "category", "anomaly_score",
    "score_percentile", "status", "potential_impact", "top_reason", "message",
)
PATTERN_HEADER = (
    "pattern_id", "file_id", "category", "occurrences", "first_seen", "last_seen",
    "services", "template", "sample_message",
)


def anomaly_rows(session: Session, file_id: int | None, limit: int) -> list[tuple[object, ...]]:
    reports, _ = list_anomalies(session, AnomalyFilters(file_id=file_id), "score_desc", 1, limit)
    rows = []
    for r in reports:
        e = r.log_entry
        reasons = r.detection_reasons or []
        rows.append((
            r.id, r.log_file_id, e.timestamp, e.level.value, e.service,
            e.error_category.value if e.error_category else "", r.anomaly_score,
            r.score_percentile, r.status.value, r.potential_impact,
            reasons[0].get("description") if reasons else "", e.message,
        ))
    return rows


def pattern_rows(session: Session, file_id: int | None, limit: int) -> list[tuple[object, ...]]:
    patterns, _ = list_patterns(session, file_id, None, None, "count_desc", 1, limit)
    return [
        (p.id, p.log_file_id, p.category.value, p.occurrence_count, p.first_seen, p.last_seen,
         "; ".join(p.services or []), p.template, p.sample_message)
        for p in patterns
    ]


def summary_rows(summary: DashboardSummary) -> list[tuple[object, ...]]:
    k = summary.kpis
    return [
        ("files_processed", k.files_processed), ("total_logs", k.total_logs),
        ("normal_events", k.normal_events), ("anomalies", k.anomalies),
        ("anomaly_percentage", k.anomaly_percentage), ("error_count", k.error_count),
        ("critical_count", k.critical_count), ("warning_count", k.warning_count),
        ("time_range_start", summary.time_range_start), ("time_range_end", summary.time_range_end),
        ("model_version", summary.model_version),
    ]


# --------------------------------------------------------------------------- #
# PDF
# --------------------------------------------------------------------------- #
_PRIMARY = colors.HexColor("#3B82F6")
_HEADER_BG = colors.HexColor("#172033")


def _styles() -> dict[str, ParagraphStyle]:
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("t", parent=base["Title"], textColor=_HEADER_BG, alignment=0),
        "h2": ParagraphStyle("h2", parent=base["Heading2"], textColor=_PRIMARY, spaceBefore=8),
        "body": ParagraphStyle("b", parent=base["BodyText"], fontSize=9, leading=11),
        "cell": ParagraphStyle("c", parent=base["BodyText"], fontSize=7, leading=8.5),
        "note": ParagraphStyle("n", parent=base["BodyText"], fontSize=8, textColor=colors.grey),
    }


def _table(header: Sequence[str], rows: Sequence[Sequence[object]], widths_mm: Sequence[float],
           style: ParagraphStyle) -> Table:
    data = [[Paragraph(f"<b>{escape(h)}</b>", style) for h in header]]
    data += [[Paragraph(escape(_cell(v))[:600], style) for v in row] for row in rows]
    table = Table(data, colWidths=[w * mm for w in widths_mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DBEAFE")),
        ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
    ]))
    return table


def build_pdf(session: Session, report_type: ReportType, file_id: int | None) -> bytes:
    st = _styles()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
        topMargin=12 * mm, bottomMargin=12 * mm, title=f"LogSense {report_type} report",
    )
    scope = f"File: {get_log_file(session, file_id).original_filename}" if file_id else "Scope: all processed files"
    summary = build_summary(session, file_id, None, None, None)
    story: list[object] = [
        Paragraph(f"LogSense — {report_type.capitalize()} Report", st["title"]),
        Paragraph(f"{escape(scope)} · Generated {utcnow():%Y-%m-%d %H:%M UTC}", st["body"]),
        Spacer(1, 4 * mm),
        Paragraph("Summary", st["h2"]),
        _table(("Metric", "Value"), summary_rows(summary), (60, 80), st["cell"]),
        Paragraph(
            "Anomaly scores are uncalibrated Isolation-Forest-style scores (higher = more unusual); "
            "they are not probabilities.", st["note"]),
    ]

    if report_type in ("anomalies", "summary"):
        rows = anomaly_rows(session, file_id, MAX_PDF_ROWS)
        story += [Paragraph(f"Top anomalies (by score, max {MAX_PDF_ROWS})", st["h2"])]
        if rows:
            # Drop file_id and potential_impact columns to fit the page width.
            slim = [(r[0], r[2], r[3], r[4], r[5], r[6], r[8], r[10], r[11]) for r in rows]
            story.append(_table(
                ("ID", "Timestamp", "Level", "Service", "Category", "Score", "Status", "Reason", "Message"),
                slim, (12, 34, 16, 26, 24, 14, 18, 50, 79), st["cell"]))
        else:
            story.append(Paragraph("No anomalies detected.", st["body"]))

    if report_type in ("errors", "summary"):
        rows = pattern_rows(session, file_id, MAX_PDF_ROWS)
        story += [Paragraph("Recurring error patterns", st["h2"])]
        if rows:
            slim = [(r[2], r[3], r[4], r[5], r[6], r[7]) for r in rows]
            story.append(_table(
                ("Category", "Count", "First seen", "Last seen", "Services", "Template"),
                slim, (28, 14, 36, 36, 40, 119), st["cell"]))
        else:
            story.append(Paragraph("No error patterns found.", st["body"]))

    doc.build(story)
    return buffer.getvalue()


def build_csv(session: Session, report_type: ReportType, file_id: int | None) -> bytes:
    if file_id is not None:
        get_log_file(session, file_id)  # 404 for unknown files
    if report_type == "anomalies":
        return _csv_bytes(ANOMALY_HEADER, anomaly_rows(session, file_id, MAX_EXPORT_ROWS))
    if report_type == "errors":
        return _csv_bytes(PATTERN_HEADER, pattern_rows(session, file_id, MAX_EXPORT_ROWS))
    summary = build_summary(session, file_id, None, None, None)
    return _csv_bytes(("metric", "value"), summary_rows(summary))
