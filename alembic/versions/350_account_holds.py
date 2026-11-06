"""account_holds: a rep holding an account when no campaign is running there (Rakesh, 6 Nov 2026).

Revision ID: 350
Revises: 349
Create Date: 2026-11-06

A new table and nothing else: no existing table or column changes. Its What's new is the next revision.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "350"
down_revision = "349"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_holds",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reason", sa.String(40), nullable=False),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("resume_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resumed_at", sa.DateTime(), nullable=True),
        sa.Column("resumed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resume_comment", sa.Text(), nullable=True),
        sa.Column("batch_id", UUID(as_uuid=True), nullable=True),
        sa.Column("review_status", sa.String(12), nullable=True),
        sa.Column("reviewed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
    )
    op.create_index("ix_account_holds_in_force", "account_holds", ["company_id", "rep_user_id"], postgresql_where=sa.text("resumed_at IS NULL"))
    op.create_index("ix_account_holds_review", "account_holds", ["review_status"], postgresql_where=sa.text("review_status = 'pending'"))


def downgrade() -> None:
    op.drop_table("account_holds")
