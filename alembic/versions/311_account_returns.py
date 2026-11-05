"""Accounts that come back are re-qualified on today's criteria (Rakesh, 5 Nov): ``account_returns``.

One row each time an account comes back (Older accounts to review, a snooze ending, an un-ignore, a review date passing), with
its re-qualification: waiting, queued and checking while it's out; decided (Target, Needs review or Non-target) or failed after.
A qualified one (Target, or Needs review Annie approved) gets an intent watch; the others stay off the watchlist. See
gtm/modules/sourcing/returning.py.

Revision ID: 311
Revises: 309 (Deploy re-points it after 310 at merge)
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "311"
down_revision = "309"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "account_returns",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("company_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("why", sa.String(24), nullable=False),
        sa.Column("sourcing_account_id", postgresql.UUID(as_uuid=True)),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("verdict", sa.String(16)),
        sa.Column("reason", sa.Text()),
        sa.Column("returned_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime()),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("approved_at", sa.DateTime()),
        sa.Column("approved_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
    )
    op.create_index("ix_account_returns_company", "account_returns", ["company_id", "returned_at"])
    op.create_index("ix_account_returns_open", "account_returns", ["status"], postgresql_where=sa.text("status IN ('waiting', 'queued', 'checking')"))


def downgrade() -> None:
    op.drop_index("ix_account_returns_open", table_name="account_returns")
    op.drop_index("ix_account_returns_company", table_name="account_returns")
    op.drop_table("account_returns")
