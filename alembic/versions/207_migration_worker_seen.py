"""When a worker last ran the migration, so the page can say if none has for a while (handoff log, 2026-10-31 14:46).

Revision ID: 207
Revises: 206
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "207"
down_revision = "206"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("migration_settings", sa.Column("last_tick_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("migration_settings", "last_tick_at")
