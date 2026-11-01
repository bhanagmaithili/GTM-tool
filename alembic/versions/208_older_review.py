"""Older assigned accounts wait for Annie (spec 31.18): a longer status, and her decision on each.

Revision ID: 208
Revises: 207
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "208"
down_revision = "207"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("migration_account_plan", "status", type_=sa.String(16), existing_type=sa.String(10), existing_nullable=False)
    op.add_column("migration_account_plan", sa.Column("revisit_on", sa.Date(), nullable=True))
    op.add_column("migration_account_plan", sa.Column("reviewed_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("migration_account_plan", sa.Column("reviewed_at", sa.DateTime(), nullable=True))
    # Where eligibility has already run, as on staging, it goes over everything again under the new rule. It only plans: nothing here spends.
    op.execute("UPDATE migration_job SET status = 'not_started', finished_at = NULL WHERE key = 'M5' AND status = 'done'")


def downgrade() -> None:
    # What's waiting for Annie goes back to what it would have been before this: part of the run.
    op.execute("UPDATE migration_account_plan SET status = CASE WHEN mode = 'skip' THEN 'skipped' ELSE 'planned' END WHERE status IN ('older_review', 'not_now', 'dropped', 'approved')")
    op.drop_column("migration_account_plan", "reviewed_at")
    op.drop_column("migration_account_plan", "reviewed_by_id")
    op.drop_column("migration_account_plan", "revisit_on")
    op.alter_column("migration_account_plan", "status", type_=sa.String(10), existing_type=sa.String(16), existing_nullable=False)
