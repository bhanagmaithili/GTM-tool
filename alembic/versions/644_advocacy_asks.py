"""Advocacy asks (Marketing, P-10): who we asked a customer for what, how it ended, and the days-between-asks rule.

Revision ID: 644
Revises: 643
Create Date: 2026-11-16

One new table and one column (default 90) on the advocacy rules row; nothing touched, nothing to backfill. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "644"
down_revision = "643"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("advocacy_settings", sa.Column("ask_cooldown_days", sa.Integer(), nullable=False, server_default="90"))
    op.create_table(
        "advocacy_asks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="asked"),
        sa.Column("asked_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("asked_on", sa.Date(), nullable=False),
        sa.Column("contact_name", sa.String(length=200), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("outcome_note", sa.Text(), nullable=True),
        sa.Column("outcome_on", sa.Date(), nullable=True),
        sa.Column("outcome_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_advocacy_asks_account", "advocacy_asks", ["account_id", "asked_on"])
    op.create_index("ix_advocacy_asks_week", "advocacy_asks", ["asked_on"])


def downgrade() -> None:
    op.drop_index("ix_advocacy_asks_week", table_name="advocacy_asks")
    op.drop_index("ix_advocacy_asks_account", table_name="advocacy_asks")
    op.drop_table("advocacy_asks")
    op.drop_column("advocacy_settings", "ask_cooldown_days")
