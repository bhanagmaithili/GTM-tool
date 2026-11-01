"""A rep can ignore a meeting or all its repeats, for a while or for good. Ending one keeps the row, so it stays on record.

Revision ID: 210
Revises: 209
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "210"
down_revision = "209"
branch_labels = None
depends_on = None


def upgrade() -> None:
    uuid = postgresql.UUID(as_uuid=True)
    op.create_table(
        "meeting_ignores",
        sa.Column("id", uuid, primary_key=True),
        sa.Column("meeting_id", uuid, sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=True),
        sa.Column("series_key", sa.Text(), nullable=True),
        sa.Column("title_key", sa.Text(), nullable=True),
        sa.Column("company_id", uuid, sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("owner_user_id", uuid, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("until", sa.DateTime(), nullable=True),
        sa.Column("created_by_id", uuid, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("ended_by_id", uuid, sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_meeting_ignores_meeting_id", "meeting_ignores", ["meeting_id"])
    op.create_index("ix_meeting_ignores_series_key", "meeting_ignores", ["series_key"])


def downgrade() -> None:
    op.drop_table("meeting_ignores")
