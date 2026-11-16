"""The channel review's saved notes and action items (G9 Learn loop).

Revision ID: 761
Revises: 746
Create Date: 2026-11-17

The number is a placeholder until Build renumbers it onto its train. Idempotent: skipped when the tables exist.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "761"
down_revision = "746"
branch_labels = None
depends_on = None


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("mkt_review_sessions"):
        op.create_table(
            "mkt_review_sessions",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("period", sa.String(8), nullable=False),
            sa.Column("period_start", sa.Date, nullable=False),
            sa.Column("notes", sa.Text, nullable=False, server_default=""),
            sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("created_at", sa.DateTime, nullable=False),
            sa.Column("updated_at", sa.DateTime, nullable=False),
            sa.UniqueConstraint("period", "period_start"),
        )
    if not inspector.has_table("mkt_review_items"):
        op.create_table(
            "mkt_review_items",
            sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
            sa.Column("session_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("mkt_review_sessions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("channel", sa.String(200)),
            sa.Column("owner_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("owner_name", sa.Text),
            sa.Column("text", sa.Text, nullable=False),
            sa.Column("due_on", sa.Date),
            sa.Column("task_id", postgresql.UUID(as_uuid=True)),
            sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
            sa.Column("created_at", sa.DateTime, nullable=False),
        )
        op.create_index("ix_mkt_review_items_session", "mkt_review_items", ["session_id"])


def downgrade() -> None:
    op.drop_table("mkt_review_items")
    op.drop_table("mkt_review_sessions")
