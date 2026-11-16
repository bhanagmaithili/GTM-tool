"""Motion A gap list: Search Console Queries/Pages uploads and their rows.

Revision ID: 679
Revises: 678
Create Date: 2026-11-16

Provisional number and parent: Build renumbers it onto the train. New tables only.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "679"
down_revision = "678"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_search_uploads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("file_name", sa.String(300), nullable=False),
        sa.Column("as_of", sa.Date, nullable=False),
        sa.Column("rows_total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rows_stored", sa.Integer, nullable=False, server_default="0"),
        sa.Column("bad", postgresql.JSONB, nullable=False, server_default="[]"),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "marketing_search_rows",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("upload_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("marketing_search_uploads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("text", sa.Text, nullable=False),
        sa.Column("clicks", sa.Integer, nullable=False, server_default="0"),
        sa.Column("impressions", sa.Integer, nullable=False, server_default="0"),
        sa.Column("ctr", sa.Numeric(8, 6), nullable=False),
        sa.Column("position", sa.Numeric(8, 3), nullable=False),
    )
    op.create_index("ix_marketing_search_rows_upload_id", "marketing_search_rows", ["upload_id"])


def downgrade() -> None:
    op.drop_index("ix_marketing_search_rows_upload_id", table_name="marketing_search_rows")
    op.drop_table("marketing_search_rows")
    op.drop_table("marketing_search_uploads")
