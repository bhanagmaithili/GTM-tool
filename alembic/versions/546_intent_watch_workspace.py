"""Intent watchlist: which workspace's Studio workflow checks a row (M3, partner intent runner).

Revision ID: 546
Revises: 545
Create Date: 2026-11-15

Adds intent_watch.workspace (sales by default, so every existing row and Sales behaviour is unchanged). The number is a placeholder until Build renumbers it.
"""
import sqlalchemy as sa
from alembic import op

revision = "546"
down_revision = "545"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("intent_watch", sa.Column("workspace", sa.String(8), nullable=False, server_default="sales"))


def downgrade() -> None:
    op.drop_column("intent_watch", "workspace")
