"""Lead feeds (Marketing, 19 Nov): a sheet's rows mapped to leads by the CRM, and each row's outcome.

Revision ID: 903
Revises: 902
Create Date: 2026-11-19

Two new tables; nothing existing is touched and nothing is seeded. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from alembic import op

revision = "903"
down_revision = "902"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lead_feeds",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(length=120), nullable=False, unique=True),
        sa.Column("channel", sa.String(length=160), nullable=False),
        sa.Column("key_id", sa.Uuid(), sa.ForeignKey("integration_keys.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("sheet_url", sa.Text(), nullable=True),
        sa.Column("column_map", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("form", sa.String(length=200), nullable=False),
        sa.Column("dedupe", sa.String(length=24), nullable=False, server_default="id_else_email_date"),
        sa.Column("retire_note", sa.Text(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("key_paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "lead_feed_rows",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("feed_id", sa.Uuid(), sa.ForeignKey("lead_feeds.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("row_ref", sa.String(length=200), nullable=True),
    )
    op.create_index("ix_lead_feed_rows_feed_at", "lead_feed_rows", ["feed_id", "at"])


def downgrade() -> None:
    op.drop_index("ix_lead_feed_rows_feed_at", table_name="lead_feed_rows")
    op.drop_table("lead_feed_rows")
    op.drop_table("lead_feeds")
