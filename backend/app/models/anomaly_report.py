from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BigIntPK, JSONType, UTCDateTime, utcnow
from app.models.enums import AnomalyStatus, ExplanationSource, enum_column_type

if TYPE_CHECKING:
    from app.models.log_entry import LogEntry
    from app.models.log_file import LogFile


class AnomalyReport(Base):
    """One row per log entry flagged as anomalous, plus its cached explanation."""

    __tablename__ = "anomaly_reports"
    __table_args__ = (
        Index("ix_anomaly_reports_file_score", "log_file_id", "anomaly_score"),
        Index("ix_anomaly_reports_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    log_entry_id: Mapped[int] = mapped_column(
        ForeignKey("log_entries.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    # Denormalised from log_entries for fast per-file filtering without a join.
    log_file_id: Mapped[int] = mapped_column(
        ForeignKey("log_files.id", ondelete="CASCADE"), nullable=False
    )
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    score_percentile: Mapped[float] = mapped_column(Float, nullable=False)
    threshold: Mapped[float] = mapped_column(Float, nullable=False)
    detection_reasons: Mapped[list[dict[str, Any]]] = mapped_column(JSONType, default=list)
    potential_impact: Mapped[str | None] = mapped_column(String(500))
    status: Mapped[AnomalyStatus] = mapped_column(
        enum_column_type(AnomalyStatus, "anomaly_status"),
        default=AnomalyStatus.OPEN,
        nullable=False,
    )
    explanation: Mapped[dict[str, Any] | None] = mapped_column(JSONType)
    explanation_source: Mapped[ExplanationSource | None] = mapped_column(
        enum_column_type(ExplanationSource, "explanation_source")
    )
    explanation_model: Mapped[str | None] = mapped_column(String(100))
    explained_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime, default=utcnow, onupdate=utcnow, nullable=False
    )

    log_entry: Mapped[LogEntry] = relationship(back_populates="anomaly_report")
    log_file: Mapped[LogFile] = relationship(back_populates="anomaly_reports")
