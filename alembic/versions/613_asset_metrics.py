"""Asset and author metrics: weekly numbers per marketing asset or author, and the upload log (M2 phase 3, item 3).

Revision ID: 613
Revises: 612
Create Date: 2026-11-16

Provisional number and parent: Build renumbers it onto the train. New tables only, no existing row is touched.
The unique index treats a missing asset or author as one value (NULLS NOT DISTINCT, Postgres 15+), so a second upload of the same week replaces the
first and never doubles, also for author-only rows.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "613"
down_revision = "612"
branch_labels = None
depends_on = None


def _user() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="SET NULL")


def upgrade() -> None:
    op.create_table(
        "asset_metric_uploads",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("file_name", sa.String(300), nullable=False),
        sa.Column("rows_total", sa.Integer, nullable=False, server_default="0"),
        sa.Column("matched", sa.Integer, nullable=False, server_default="0"),
        sa.Column("unmatched", postgresql.JSONB, nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "asset_metrics",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("marketing_assets.id", ondelete="CASCADE")),
        sa.Column("author_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("week_start", sa.Date, nullable=False),
        sa.Column("source", sa.String(40), nullable=False),
        sa.Column("metric", sa.Text, nullable=False),
        sa.Column("value", sa.Numeric(18, 4), nullable=False),
        sa.Column("upload_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("asset_metric_uploads.id", ondelete="SET NULL")),
        sa.Column("note", sa.Text),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("asset_id IS NOT NULL OR author_id IS NOT NULL", name="ck_asset_metrics_target"),
        sa.CheckConstraint("source IN ('search_console','linkedin','manual','brevo','g2','other')", name="ck_asset_metrics_source"),
    )
    op.execute("CREATE UNIQUE INDEX uq_asset_metrics_key ON asset_metrics (asset_id, author_id, week_start, source, metric) NULLS NOT DISTINCT")
    op.create_index("ix_asset_metrics_asset_week", "asset_metrics", ["asset_id", "week_start"])
    op.create_index("ix_asset_metrics_author_week", "asset_metrics", ["author_id", "week_start"])


def downgrade() -> None:
    op.drop_table("asset_metrics")
    op.drop_table("asset_metric_uploads")
