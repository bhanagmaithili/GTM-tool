"""A rep pausing a campaign by hand, with why (spec section 30).

Revision ID: 200
Revises: 199
Create Date: 2026-10-31
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "200"
down_revision = "199"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "campaign_pause",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("enrollment_id", UUID(as_uuid=True), sa.ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("deal_id", UUID(as_uuid=True), sa.ForeignKey("deals.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("resume_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resumed_at", sa.DateTime(), nullable=True),
        sa.Column("resumed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resume_comment", sa.Text(), nullable=True),
    )
    op.create_index("ix_campaign_pause_contact", "campaign_pause", ["contact_id", "created_at"])
    op.create_index("ix_campaign_pause_company", "campaign_pause", ["account_company_id", "created_at"])
    op.create_index("ix_campaign_pause_rep_open", "campaign_pause", ["rep_user_id"], postgresql_where=sa.text("resumed_at IS NULL"))
    op.create_index("uq_campaign_pause_one_open", "campaign_pause", ["enrollment_id"], unique=True, postgresql_where=sa.text("resumed_at IS NULL"))


def downgrade() -> None:
    op.drop_table("campaign_pause")
