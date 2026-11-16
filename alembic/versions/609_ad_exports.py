"""Ads export uploads: one row per uploaded LinkedIn or Reddit export (16 Nov).

Revision ID: 609
Revises: 608
Create Date: 2026-11-16

Additive: a new table, nothing existing is touched. The number and parent are placeholders for Build to renumber on landing.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "609"
down_revision = "608"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ad_exports",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("period_from", sa.Date),
        sa.Column("period_to", sa.Date),
        sa.Column("file_name", sa.String(300), nullable=False),
        sa.Column("rows", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("totals", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("studio_run_id", postgresql.UUID(as_uuid=True)),
        sa.Column("review", postgresql.JSONB),
        sa.Column("status", sa.String(24), nullable=False, server_default="stored"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_ad_exports_created_at", "ad_exports", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_ad_exports_created_at", table_name="ad_exports")
    op.drop_table("ad_exports")
