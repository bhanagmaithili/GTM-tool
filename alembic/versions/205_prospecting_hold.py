"""The prospecting hold (spec 31.16): M2b, and "Start Studio runs" split into three.

Revision ID: 205
Revises: 204
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "205"
down_revision = "204"
branch_labels = None
depends_on = None

_STARTS = ("intent", "resourcing", "prospecting")


def upgrade() -> None:
    for which in _STARTS:
        op.add_column("migration_settings", sa.Column(f"{which}_started_at", sa.DateTime(), nullable=True))
        op.add_column("migration_settings", sa.Column(f"{which}_started_by", UUID(as_uuid=True), nullable=True))
    op.add_column("migration_settings", sa.Column("existing_folder_link", sa.Text(), nullable=True))
    op.add_column("migration_settings", sa.Column("existing_reader_id", UUID(as_uuid=True), nullable=True))
    # Whoever clicked the old button meant all three, except that prospecting now waits for M2b as well.
    op.execute("UPDATE migration_settings SET intent_started_at = studio_started_at, intent_started_by = studio_started_by, resourcing_started_at = studio_started_at, resourcing_started_by = studio_started_by, prospecting_started_at = studio_started_at, prospecting_started_by = studio_started_by")
    op.drop_column("migration_settings", "studio_started_by")
    op.drop_column("migration_settings", "studio_started_at")
    op.execute("INSERT INTO migration_job (key) VALUES ('M2b')")


def downgrade() -> None:
    op.execute("DELETE FROM migration_change WHERE batch_id IN (SELECT id FROM migration_batch WHERE job_key = 'M2b')")
    op.execute("DELETE FROM migration_batch WHERE job_key = 'M2b'")
    op.execute("DELETE FROM migration_job WHERE key = 'M2b'")
    op.add_column("migration_settings", sa.Column("studio_started_at", sa.DateTime(), nullable=True))
    op.add_column("migration_settings", sa.Column("studio_started_by", UUID(as_uuid=True), nullable=True))
    op.execute("UPDATE migration_settings SET studio_started_at = prospecting_started_at, studio_started_by = prospecting_started_by")
    op.drop_column("migration_settings", "existing_reader_id")
    op.drop_column("migration_settings", "existing_folder_link")
    for which in reversed(_STARTS):
        op.drop_column("migration_settings", f"{which}_started_by")
        op.drop_column("migration_settings", f"{which}_started_at")
