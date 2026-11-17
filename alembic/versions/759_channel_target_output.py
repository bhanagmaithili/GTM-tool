"""Control panel: a channel's Target output (X-9).

Revision ID: 759
Revises: 758
Create Date: 2026-11-17

Two nullable columns on mp_channel: target_count and target_per (week, fortnight, month or once). Empty means not set, so nothing changes until someone sets one. The number is a
placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "759"
down_revision = "758"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mp_channel", sa.Column("target_count", sa.Integer(), nullable=True))
    op.add_column("mp_channel", sa.Column("target_per", sa.String(10), nullable=True))


def downgrade() -> None:
    op.drop_column("mp_channel", "target_per")
    op.drop_column("mp_channel", "target_count")
