"""Annie's review of a rep's pause: scope, one batch per Pause, and the review (Rakesh, 4 Nov).

Revision ID: 287
Revises: 281
Create Date: 2026-11-04

Existing pauses get no review status: they were never waiting for one.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "287"
down_revision = "281"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("campaign_pause", sa.Column("scope", sa.String(10), nullable=False, server_default="person"))
    op.add_column("campaign_pause", sa.Column("batch_id", UUID(as_uuid=True)))
    op.add_column("campaign_pause", sa.Column("review_status", sa.String(12)))
    op.add_column("campaign_pause", sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("campaign_pause", sa.Column("reviewed_at", sa.DateTime()))
    op.add_column("campaign_pause", sa.Column("review_note", sa.Text()))
    op.create_index("ix_campaign_pause_review_pending", "campaign_pause", ["created_at"], postgresql_where=sa.text("review_status = 'pending'"))
    op.create_index("ix_campaign_pause_batch", "campaign_pause", ["batch_id"])


def downgrade() -> None:
    op.drop_index("ix_campaign_pause_batch", table_name="campaign_pause")
    op.drop_index("ix_campaign_pause_review_pending", table_name="campaign_pause")
    for name in ("review_note", "reviewed_at", "reviewed_by", "review_status", "batch_id", "scope"):
        op.drop_column("campaign_pause", name)
