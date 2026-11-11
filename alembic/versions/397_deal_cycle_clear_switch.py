"""Deal cycle settings: the switch that lets cards clear when the rep acts (11 Nov 2026).

Revision ID: 397
Revises: 396
Create Date: 2026-11-11

One boolean on deal_cycle_settings, off by default, so nothing clears until an admin turns it on.
Number from Deploy's file (My Day's column was first written inside 396, which was already live).
"""
import sqlalchemy as sa
from alembic import op

revision = "397"
down_revision = "396"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("deal_cycle_settings", sa.Column("clear_on_activity", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("deal_cycle_settings", "clear_on_activity")
