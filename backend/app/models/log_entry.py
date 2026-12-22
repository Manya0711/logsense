from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, SmallInteger, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BigIntPK, UTCDateTime
from app.models.enums import ErrorCategory, LogLevel, enum_column_type

if TYPE_CHECKING:
    from app.models.anomaly_report import AnomalyReport
    from app.models.log_file import LogFile


class LogEntry(Base):
    __tablename__ = "log_entries"
    __table_args__ = (
        Index("ix_log_entries_file_time", "log_file_id", "timestamp"),
        Index("ix_log_entries_file_line", "log_file_id", "line_number"),
        Index("ix_log_entries_level", "level"),
        Index("ix_log_entries_service", "service"),
        Index("ix_log_entries_template_hash", "template_hash"),
        Index(
            "ix_log_entries_anomaly_score",
            text("anomaly_score DESC"),
            postgresql_where=text("is_anomaly"),
            sqlite_where=text("is_anomaly = 1"),
        ),
    )

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True)
    log_file_id: Mapped[int] = mapped_column(
        ForeignKey("log_files.id", ondelete="CASCADE"), nullable=False
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    timestamp: Mapped[datetime | None] = mapped_column(UTCDateTime)
    timestamp_inferred: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    level: Mapped[LogLevel] = mapped_column(enum_column_type(LogLevel, "log_level"), nullable=False)
    service: Mapped[str] = mapped_column(String(100), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    raw_line: Mapped[str] = mapped_column(Text, nullable=False)
    template: Mapped[str] = mapped_column(Text, nullable=False)
    template_hash: Mapped[str] = mapped_column(String(16), nullable=False)
    http_status: Mapped[int | None] = mapped_column(SmallInteger)
    latency_ms: Mapped[float | None] = mapped_column(Float)
    error_category: Mapped[ErrorCategory | None] = mapped_column(
        enum_column_type(ErrorCategory, "error_category_entry")
    )
    anomaly_score: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    log_file: Mapped[LogFile] = relationship(back_populates="entries")
    anomaly_report: Mapped[AnomalyReport | None] = relationship(
        back_populates="log_entry", uselist=False, passive_deletes=True
    )
