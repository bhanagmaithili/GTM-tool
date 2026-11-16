"""A marketing signal can be marked acted on, with when and by whom (build 5 of the 33). Placeholder number: Build renumbers.

Revision ID: 598
Revises: 595
"""
import sqlalchemy as sa
from alembic import op

revision = "598"
down_revision = "595"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("intent_signal", sa.Column("acted_on_at", sa.DateTime(), nullable=True))
    op.add_column("intent_signal", sa.Column("acted_on_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))


def downgrade() -> None:
    op.drop_column("intent_signal", "acted_on_by_id")
    op.drop_column("intent_signal", "acted_on_at")
