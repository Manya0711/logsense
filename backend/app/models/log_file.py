from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, UTCDateTime, utcnow
from app.models.enums import FileStatus, enum_column_type

if TYPE_CHECKING:
    from app.models.anomaly_report import AnomalyReport
    from app.models.error_pattern import ErrorPattern
    from app.models.log_entry import LogEntry
    from app.models.user import User


class LogFile(Base):
    __tablename__ = "log_files"
    __table_args__ = (
        Index("ix_log_files_user_uploaded", "user_id", "uploaded_at"),
        Index("ix_log_files_status", "status"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_format: Mapped[str] = mapped_column(String(10), nullable=False)
    detected_format: Mapped[str | None] = mapped_column(String(20))
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    status: Mapped[FileStatus] = mapped_column(
        enum_column_type(FileStatus, "file_status"), default=FileStatus.PENDING, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text)

    total_lines: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    parsed_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    invalid_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    duplicate_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    anomaly_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    model_version: Mapped[str | None] = mapped_column(String(50))

    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)
    processing_started_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    processed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    user: Mapped[User] = relationship(back_populates="log_files")
    entries: Mapped[list[LogEntry]] = relationship(
        back_populates="log_file", cascade="all, delete-orphan", passive_deletes=True
    )
    anomaly_reports: Mapped[list[AnomalyReport]] = relationship(
        back_populates="log_file", cascade="all, delete-orphan", passive_deletes=True
    )
    error_patterns: Mapped[list[ErrorPattern]] = relationship(
        back_populates="log_file", cascade="all, delete-orphan", passive_deletes=True
    )
