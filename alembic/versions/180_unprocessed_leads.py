"""Unprocessed leads: rows the LinkedIn sheet automation could not add.

Maithili's migration 155 on her branch, renumbered to follow this branch's chain.

Revision ID: 180
Revises: 179
Create Date: 2026-10-29
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "180"
down_revision = "179"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "unprocessed_leads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_unprocessed_leads_source", "unprocessed_leads", ["source"])
    op.create_index("ix_unprocessed_leads_created_at", "unprocessed_leads", ["created_at"])
    op.create_index("ix_unprocessed_leads_resolved_at", "unprocessed_leads", ["resolved_at"])


def downgrade() -> None:
    op.drop_table("unprocessed_leads")
