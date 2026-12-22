"""trigram indexes for substring search (PostgreSQL only)

Log Explorer and Anomaly search use ILIKE '%term%', which no B-tree index can
serve. On PostgreSQL with the pg_trgm extension available, GIN trigram indexes
let these searches use an index scan. Elsewhere (SQLite, or a PostgreSQL build
without pg_trgm) this migration does nothing and search still works, unindexed.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22 11:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INDEXES = {
    "ix_log_entries_message_trgm": ("log_entries", "message"),
    "ix_error_patterns_template_trgm": ("error_patterns", "template"),
}


def _trigram_available() -> bool:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return False
    found = bind.execute(sa.text("SELECT 1 FROM pg_available_extensions WHERE name = 'pg_trgm'")).first()
    return found is not None


def upgrade() -> None:
    if not _trigram_available():
        return
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for name, (table, column) in INDEXES.items():
        op.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {table} USING gin ({column} gin_trgm_ops)")


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    for name in INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}")
    # The extension is left installed: other objects may depend on it.
