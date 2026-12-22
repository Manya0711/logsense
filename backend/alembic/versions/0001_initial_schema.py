"""initial schema

Revision ID: 0001
Revises:
Create Date: 2026-12-21 20:02:36.800064
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '0001'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('users',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('email', sa.String(length=255), nullable=False),
    sa.Column('full_name', sa.String(length=255), nullable=True),
    sa.Column('hashed_password', sa.String(length=255), nullable=True),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_table('log_files',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('original_filename', sa.String(length=255), nullable=False),
    sa.Column('stored_path', sa.String(length=500), nullable=False),
    sa.Column('file_format', sa.String(length=10), nullable=False),
    sa.Column('detected_format', sa.String(length=20), nullable=True),
    sa.Column('size_bytes', sa.BigInteger(), nullable=False),
    sa.Column('status', sa.Enum('pending', 'processing', 'completed', 'failed', name='file_status', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('total_lines', sa.Integer(), nullable=False),
    sa.Column('parsed_count', sa.Integer(), nullable=False),
    sa.Column('invalid_count', sa.Integer(), nullable=False),
    sa.Column('duplicate_count', sa.Integer(), nullable=False),
    sa.Column('anomaly_count', sa.Integer(), nullable=False),
    sa.Column('error_count', sa.Integer(), nullable=False),
    sa.Column('model_version', sa.String(length=50), nullable=True),
    sa.Column('uploaded_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('processing_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_log_files_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_log_files'))
    )
    op.create_index('ix_log_files_status', 'log_files', ['status'], unique=False)
    op.create_index('ix_log_files_user_uploaded', 'log_files', ['user_id', 'uploaded_at'], unique=False)

    op.create_table('error_patterns',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('log_file_id', sa.Integer(), nullable=False),
    sa.Column('category', sa.Enum('DB_CONNECTION', 'AUTH_FAILURE', 'HTTP_5XX', 'TIMEOUT', 'MEMORY', 'OTHER', name='error_category', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('signature', sa.String(length=16), nullable=False),
    sa.Column('template', sa.Text(), nullable=False),
    sa.Column('sample_message', sa.Text(), nullable=False),
    sa.Column('occurrence_count', sa.Integer(), nullable=False),
    sa.Column('services', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('first_seen', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_seen', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['log_file_id'], ['log_files.id'], name=op.f('fk_error_patterns_log_file_id_log_files'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_error_patterns')),
    sa.UniqueConstraint('log_file_id', 'category', 'signature', name='uq_error_patterns_file_sig')
    )
    op.create_index('ix_error_patterns_category', 'error_patterns', ['category'], unique=False)
    op.create_index('ix_error_patterns_file_count', 'error_patterns', ['log_file_id', 'occurrence_count'], unique=False)

    op.create_table('log_entries',
    sa.Column('id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('log_file_id', sa.Integer(), nullable=False),
    sa.Column('line_number', sa.Integer(), nullable=False),
    sa.Column('timestamp', sa.DateTime(timezone=True), nullable=True),
    sa.Column('timestamp_inferred', sa.Boolean(), nullable=False),
    sa.Column('level', sa.Enum('DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL', 'UNKNOWN', name='log_level', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('service', sa.String(length=100), nullable=False),
    sa.Column('message', sa.Text(), nullable=False),
    sa.Column('raw_line', sa.Text(), nullable=False),
    sa.Column('template', sa.Text(), nullable=False),
    sa.Column('template_hash', sa.String(length=16), nullable=False),
    sa.Column('http_status', sa.SmallInteger(), nullable=True),
    sa.Column('latency_ms', sa.Float(), nullable=True),
    sa.Column('error_category', sa.Enum('DB_CONNECTION', 'AUTH_FAILURE', 'HTTP_5XX', 'TIMEOUT', 'MEMORY', 'OTHER', name='error_category_entry', native_enum=False, create_constraint=True), nullable=True),
    sa.Column('anomaly_score', sa.Float(), nullable=False),
    sa.Column('is_anomaly', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['log_file_id'], ['log_files.id'], name=op.f('fk_log_entries_log_file_id_log_files'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_log_entries'))
    )
    op.create_index('ix_log_entries_file_line', 'log_entries', ['log_file_id', 'line_number'], unique=False)
    op.create_index('ix_log_entries_file_time', 'log_entries', ['log_file_id', 'timestamp'], unique=False)
    op.create_index('ix_log_entries_level', 'log_entries', ['level'], unique=False)
    op.create_index('ix_log_entries_service', 'log_entries', ['service'], unique=False)
    op.create_index('ix_log_entries_template_hash', 'log_entries', ['template_hash'], unique=False)
    # Partial index: only anomalous rows, ordered by score (anomaly ranking queries).
    op.create_index(
        'ix_log_entries_anomaly_score',
        'log_entries',
        [sa.text('anomaly_score DESC')],
        unique=False,
        postgresql_where=sa.text('is_anomaly'),
        sqlite_where=sa.text('is_anomaly = 1'),
    )

    op.create_table('anomaly_reports',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('log_entry_id', sa.BigInteger().with_variant(sa.Integer(), 'sqlite'), nullable=False),
    sa.Column('log_file_id', sa.Integer(), nullable=False),
    sa.Column('anomaly_score', sa.Float(), nullable=False),
    sa.Column('score_percentile', sa.Float(), nullable=False),
    sa.Column('threshold', sa.Float(), nullable=False),
    sa.Column('detection_reasons', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('potential_impact', sa.String(length=500), nullable=True),
    sa.Column('status', sa.Enum('open', 'acknowledged', 'resolved', name='anomaly_status', native_enum=False, create_constraint=True), nullable=False),
    sa.Column('explanation', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=True),
    sa.Column('explanation_source', sa.Enum('llm', 'rule_based', name='explanation_source', native_enum=False, create_constraint=True), nullable=True),
    sa.Column('explanation_model', sa.String(length=100), nullable=True),
    sa.Column('explained_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['log_entry_id'], ['log_entries.id'], name=op.f('fk_anomaly_reports_log_entry_id_log_entries'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['log_file_id'], ['log_files.id'], name=op.f('fk_anomaly_reports_log_file_id_log_files'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_anomaly_reports')),
    sa.UniqueConstraint('log_entry_id', name=op.f('uq_anomaly_reports_log_entry_id'))
    )
    op.create_index('ix_anomaly_reports_file_score', 'anomaly_reports', ['log_file_id', 'anomaly_score'], unique=False)
    op.create_index('ix_anomaly_reports_status', 'anomaly_reports', ['status'], unique=False)



def downgrade() -> None:
    op.drop_index('ix_anomaly_reports_status', table_name='anomaly_reports')
    op.drop_index('ix_anomaly_reports_file_score', table_name='anomaly_reports')

    op.drop_table('anomaly_reports')
    op.drop_index('ix_log_entries_anomaly_score', table_name='log_entries')
    op.drop_index('ix_log_entries_template_hash', table_name='log_entries')
    op.drop_index('ix_log_entries_service', table_name='log_entries')
    op.drop_index('ix_log_entries_level', table_name='log_entries')
    op.drop_index('ix_log_entries_file_time', table_name='log_entries')
    op.drop_index('ix_log_entries_file_line', table_name='log_entries')

    op.drop_table('log_entries')
    op.drop_index('ix_error_patterns_file_count', table_name='error_patterns')
    op.drop_index('ix_error_patterns_category', table_name='error_patterns')

    op.drop_table('error_patterns')
    op.drop_index('ix_log_files_user_uploaded', table_name='log_files')
    op.drop_index('ix_log_files_status', table_name='log_files')

    op.drop_table('log_files')
    op.drop_table('users')
