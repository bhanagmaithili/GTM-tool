"""Why a campaign waits to start: a start reason on enrollments, and Keep waiting (14 Nov).

Revision ID: 495
Revises: 494
Create Date: 2026-11-14

Rakesh, 14 Nov (W7): every start date shown says why (Nurture, ...), and a rep can hide a line of "Not waiting for room" until its reason changes.
``enrollments.start_reason`` is nullable and set when a row is made; older rows stay empty and read as a plain date (no backfill). ``outreach_waiting_ack`` holds one row per hidden line.
The number is a placeholder: Build renumbers on landing.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "495"
down_revision = "494"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("enrollments", sa.Column("start_reason", sa.String(16), nullable=True))
    op.create_table(
        "outreach_waiting_ack",
        sa.Column("enrollment_id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", postgresql.UUID(as_uuid=True), nullable=False, index=True),
        sa.Column("reason_key", sa.String(80), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("outreach_waiting_ack")
    op.drop_column("enrollments", "start_reason")
