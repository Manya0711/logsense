from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, JSONType, UTCDateTime
from app.models.enums import ErrorCategory, enum_column_type

if TYPE_CHECKING:
    from app.models.log_file import LogFile


class ErrorPattern(Base):
    """A group of similar error messages (same category + template) within one file."""

    __tablename__ = "error_patterns"
    __table_args__ = (
        UniqueConstraint("log_file_id", "category", "signature", name="uq_error_patterns_file_sig"),
        Index("ix_error_patterns_category", "category"),
        Index("ix_error_patterns_file_count", "log_file_id", "occurrence_count"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    log_file_id: Mapped[int] = mapped_column(
        ForeignKey("log_files.id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[ErrorCategory] = mapped_column(
        enum_column_type(ErrorCategory, "error_category"), nullable=False
    )
    signature: Mapped[str] = mapped_column(String(16), nullable=False)
    template: Mapped[str] = mapped_column(Text, nullable=False)
    sample_message: Mapped[str] = mapped_column(Text, nullable=False)
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False)
    services: Mapped[list[str]] = mapped_column(JSONType, default=list)
    first_seen: Mapped[datetime | None] = mapped_column(UTCDateTime)
    last_seen: Mapped[datetime | None] = mapped_column(UTCDateTime)

    log_file: Mapped[LogFile] = relationship(back_populates="error_patterns")
