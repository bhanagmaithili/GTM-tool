"""Daily event readiness reports (E46-4).

Revision ID: 862
Revises: 861
Create Date: 2026-11-17

One row per event per day in the event's last three weeks. The number is a placeholder until Build renumbers it onto its train.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "862"
down_revision = "861"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "event_readiness_reports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("ready", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("days_to_go", sa.Integer(), nullable=False),
        sa.Column("gaps", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("workspace", sa.String(), nullable=False, server_default="sales"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "day", name="uq_event_readiness_day"),
    )
    op.create_index("ix_event_readiness_reports_event_id", "event_readiness_reports", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_event_readiness_reports_event_id", table_name="event_readiness_reports")
    op.drop_table("event_readiness_reports")
