"""Expansion plays (D42): what accepting a play made, what raised it, and the daily check's switch.

Revision ID: 762
Revises: 761
Create Date: 2026-11-17

Adds columns only (all nullable or defaulted) and swaps the one-play-per-milestone index for one-play-per-milestone-and-trigger, so a later
moment (an anniversary, a renewal coming up) can raise its own card. Nothing is backfilled and the daily check is OFF. The number is a
placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "762"
down_revision = "761"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("expansion_plays", sa.Column("trigger", sa.String(length=24), server_default="go_live", nullable=False))
    op.add_column("expansion_plays", sa.Column("deal_id", sa.Uuid(), nullable=True))
    op.add_column("expansion_plays", sa.Column("draft_id", sa.Uuid(), nullable=True))
    op.add_column("expansion_settings", sa.Column("daily_check", sa.Boolean(), server_default="false", nullable=False))
    op.drop_index("uq_expansion_plays_milestone", table_name="expansion_plays")
    op.create_index("uq_expansion_plays_milestone_trigger", "expansion_plays", ["milestone_id", "trigger"], unique=True)


def downgrade() -> None:
    op.drop_index("uq_expansion_plays_milestone_trigger", table_name="expansion_plays")
    op.execute("DELETE FROM expansion_plays WHERE trigger <> 'go_live'")
    op.create_index("uq_expansion_plays_milestone", "expansion_plays", ["milestone_id"], unique=True)
    op.drop_column("expansion_settings", "daily_check")
    op.drop_column("expansion_plays", "draft_id")
    op.drop_column("expansion_plays", "deal_id")
    op.drop_column("expansion_plays", "trigger")
