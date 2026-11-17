"""The event's own do-not-contact list: table event_dnc (E47-2).

Revision ID: 852
Revises: 851
Create Date: 2026-11-18

The number is a placeholder until Build renumbers it onto its train.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "852"
down_revision = "851"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "event_dnc",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("value", sa.String(320), nullable=False),
        sa.Column("filename", sa.String(), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "workspace", "value", name="uq_event_dnc_value"),
    )
    op.create_index("ix_event_dnc_event_id", "event_dnc", ["event_id"])


def downgrade() -> None:
    op.drop_index("ix_event_dnc_event_id", table_name="event_dnc")
    op.drop_table("event_dnc")
