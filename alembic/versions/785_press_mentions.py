"""Press mentions (Marketing, fix-list #21 B21-3): the outlet and URL rows listed with a month's mentions entry.

Revision ID: 785
Revises: 784
Create Date: 2026-11-17

One new table; nothing touched. The counts themselves go to mp_metric_value (no schema change). The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "785"
down_revision = "784"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "press_mentions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("outlet", sa.String(length=200), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("author", sa.String(length=200), nullable=True),
        sa.Column("target_id", sa.Uuid(), sa.ForeignKey("press_targets.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("uq_press_mentions_month_url", "press_mentions", ["month", sa.text("lower(url)")], unique=True)
    op.create_index("ix_press_mentions_target", "press_mentions", ["target_id"])


def downgrade() -> None:
    op.drop_index("ix_press_mentions_target", table_name="press_mentions")
    op.drop_index("uq_press_mentions_month_url", table_name="press_mentions")
    op.drop_table("press_mentions")
