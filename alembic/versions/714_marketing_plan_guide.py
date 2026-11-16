"""Control panel: the How it feeds tab as editable data (Ask 24).

Revision ID: 714
Revises: 713
Create Date: 2026-11-16

One new table, mp_guide: a row appears only when an admin edits a block; until then the page reads the shipped default. No data is loaded. The number is a placeholder
until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "714"
down_revision = "713"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mp_guide",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("block", sa.String(20), nullable=False, unique=True),
        sa.Column("rows", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("updated_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("mp_guide")
