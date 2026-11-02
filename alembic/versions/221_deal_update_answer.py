"""Remember who asked for an update on a deal, and what came back.

Revision ID: 221
Revises: 220
Create Date: 2026-11-01

Ask for update told the deal's owner and left the asker to look for the answer. These let the deal cycle's
minute spot the owner's note or next step (``gtm.modules.dealcycle.dayreview.scan_answers``), tell the one
who asked, and show the answer on the row. Additive and nullable; nothing is backfilled, so an ask from
before this has no one to tell.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "221"
down_revision = "220"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deal_cycle_state", sa.Column("update_asked_by_id", UUID(as_uuid=True), nullable=True))
    op.add_column("deal_cycle_state", sa.Column("update_answered_at", sa.DateTime(), nullable=True))
    op.add_column("deal_cycle_state", sa.Column("update_answer", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("deal_cycle_state", "update_answer")
    op.drop_column("deal_cycle_state", "update_answered_at")
    op.drop_column("deal_cycle_state", "update_asked_by_id")
