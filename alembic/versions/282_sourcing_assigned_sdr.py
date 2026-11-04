"""Account Backlog: Assign SDR next to Assign AE (Annie's feedback, P0 4 Nov).

The SDR Annie picks is kept on the backlog row and written to the account's SDR, with its prospects, once there's an account
(app/tasks/sourcing.py sync_sdr_assignments); sdr_synced_at says it's done. Both empty on every existing row.

Revision ID: 282
Revises: 276
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "282"
down_revision = "276"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sourcing_accounts", sa.Column("assigned_sdr_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("sdr_synced_at", sa.DateTime(), nullable=True))


def downgrade() -> None:
    op.drop_column("sourcing_accounts", "sdr_synced_at")
    op.drop_column("sourcing_accounts", "assigned_sdr_id")
