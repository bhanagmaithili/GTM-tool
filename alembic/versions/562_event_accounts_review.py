"""Event accounts review (Events accounts review, phase A): a review state on each event account row, and an append-only history of every decision.

Revision ID: 562
Revises: 561
Create Date: 2026-11-16

Provisional number: Build renumbers it onto the train. Every EXISTING row becomes ``approved`` (the column's default), so no event's list changes
when this ships. The history table carries a ``workspace`` column (default 'sales') for Partnerships later. Nothing is sent and nothing is deleted.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "562"
down_revision = "561"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("event_accounts", sa.Column("review_state", sa.String(12), nullable=False, server_default="approved"))
    op.add_column("event_accounts", sa.Column("review_comment", sa.Text))
    op.add_column("event_accounts", sa.Column("reviewed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.add_column("event_accounts", sa.Column("reviewed_at", sa.DateTime))
    op.create_index("ix_event_accounts_review", "event_accounts", ["event_id", "review_state"])
    op.create_table(
        "event_account_reviews",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("row_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("event_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("state", sa.String(12), nullable=False),
        sa.Column("comment", sa.Text),
        sa.Column("by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_event_account_reviews_row", "event_account_reviews", ["row_id", "at"])


def downgrade() -> None:
    op.drop_index("ix_event_account_reviews_row", table_name="event_account_reviews")
    op.drop_table("event_account_reviews")
    op.drop_index("ix_event_accounts_review", table_name="event_accounts")
    for column in ("reviewed_at", "reviewed_by_id", "review_comment", "review_state"):
        op.drop_column("event_accounts", column)
