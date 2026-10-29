"""Who is in the CRM right now: one row per person, touched by the app's heartbeat while it's open. ``last_seen_at``
moves while a tab is open (even in the background); ``last_active_at`` only while they're using it. No foreign keys, so
it never blocks deleting a user.

Revision ID: 179
Revises: 178
Create Date: 2026-10-29
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "179"
down_revision = "178"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_presence",
        sa.Column("user_id", UUID(as_uuid=True), primary_key=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("user_presence")
