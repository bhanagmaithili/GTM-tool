"""Event spend lines and their history (16 Nov, Events E2).

Revision ID: 620
Revises: 615
Create Date: 2026-11-16

Two new tables, nothing backfilled. Every row carries a workspace (default Sales). The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "620"
down_revision = "615"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "event_spend_lines",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("category", sa.String(60), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("vendor", sa.String(160), nullable=True),
        sa.Column("spent_on", sa.Date(), nullable=True),
        sa.Column("approval_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("event_approvals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_event_spend_lines_event_id", "event_spend_lines", ["event_id"])
    op.create_table(
        "event_spend_line_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("line_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
    )
    op.create_index("ix_event_spend_line_history_event_id", "event_spend_line_history", ["event_id"])
    op.create_index("ix_event_spend_line_history_line_id", "event_spend_line_history", ["line_id"])


def downgrade() -> None:
    op.drop_table("event_spend_line_history")
    op.drop_table("event_spend_lines")
