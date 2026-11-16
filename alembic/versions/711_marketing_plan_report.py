"""Control panel: what each motion's report holds and who it is for (Ask 20).

Revision ID: 711
Revises: 710
Create Date: 2026-11-16

One new table, mp_report, one row per motion when an admin edits it. No data is loaded; a motion with no row reports every part and has no recipients. The number is a
placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "711"
down_revision = "710"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mp_report",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("motion_id", sa.Uuid(), sa.ForeignKey("mp_motion.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("sections", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("recipients", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("updated_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("mp_report")
