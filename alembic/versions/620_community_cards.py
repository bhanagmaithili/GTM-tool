"""Community cards (Marketing, P-17): a thread in a community that someone should answer, and the link to the answer.

Revision ID: 620
Revises: 615
Create Date: 2026-11-16

One new table; nothing touched, nothing to backfill. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "620"
down_revision = "615"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "community_cards",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("platform", sa.String(length=16), nullable=False),
        sa.Column("thread_url", sa.Text(), nullable=False),
        sa.Column("asked_by_name", sa.String(length=200), nullable=True),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("suggested_reply", sa.Text(), nullable=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="new"),
        sa.Column("answer_url", sa.Text(), nullable=True),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
        sa.Column("answered_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("skip_reason", sa.Text(), nullable=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_community_cards_status", "community_cards", ["status", "created_at"])
    op.create_index("ix_community_cards_answered", "community_cards", ["answered_at"])


def downgrade() -> None:
    op.drop_index("ix_community_cards_answered", table_name="community_cards")
    op.drop_index("ix_community_cards_status", table_name="community_cards")
    op.drop_table("community_cards")
