"""The daily FAQ check: one row per rep per check, with the questions picked, the answers and how they were marked.

Revision ID: 917
Revises: 916
Create Date: 2026-11-25

Schema only, additive, reversible, no backfill, no seed:
  * faq_check: id, user_id, created_at, completed_at (null until answered), items (jsonb), percent.
Downgrade drops the table.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "917"
down_revision = "916"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "faq_check",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime()),
        sa.Column("items", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("percent", sa.Integer()),
    )
    op.create_index("ix_faq_check_user_id_created_at", "faq_check", ["user_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_faq_check_user_id_created_at", table_name="faq_check")
    op.drop_table("faq_check")
