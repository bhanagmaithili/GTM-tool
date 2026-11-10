"""deal_merges: the journal of each deal merge, so a merge can be undone for 7 days.

Revision ID: 376
Revises: 375
Create Date: 2026-11-10

One row per merge (one deal folded into another): who, when, what moved (row ids per table, so an undo puts exactly those back), the
survivor's fields that were filled from the other deal (with what they were), and the last day it can be undone. Nothing is hard-deleted.
Number from Deploy's file; re-point down_revision if the train moved.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "376"
down_revision = "375"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "deal_merges",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("survivor_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("loser_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("deals.id"), nullable=False),
        sa.Column("merged_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("merged_at", sa.DateTime(), nullable=False),
        sa.Column("undo_until", sa.DateTime(), nullable=False),
        sa.Column("undone_at", sa.DateTime(), nullable=True),
        sa.Column("undone_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("summary", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("journal", postgresql.JSONB(), nullable=False, server_default="{}"),
    )
    op.create_index("ix_deal_merges_survivor", "deal_merges", ["survivor_id"])
    op.create_index("ix_deal_merges_loser", "deal_merges", ["loser_id"])


def downgrade() -> None:
    op.drop_table("deal_merges")
