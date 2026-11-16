"""Google sync: its settings row (switch OFF, sealed key), its run log, and 'ga4' as a metric source.

Revision ID: 722
Revises: 721
Create Date: 2026-11-16

The number is a placeholder until Build renumbers it onto its train. Nothing is switched on and nothing calls Google.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "722"
down_revision = "721"
branch_labels = None
depends_on = None

_OLD = "source IN ('search_console','linkedin','manual','brevo','g2','other')"
_NEW = "source IN ('search_console','linkedin','manual','brevo','g2','other','ga4')"


def upgrade() -> None:
    op.create_table(
        "marketing_google_sync",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("gsc_site", sa.String(200), nullable=False, server_default="sc-domain:beacon.li"),
        sa.Column("ga4_property", sa.String(40), nullable=False, server_default="485816560"),
        sa.Column("service_account_key", sa.Text),
        sa.Column("service_account_email", sa.String(300)),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.Column("last_week_start", sa.Date),
        sa.Column("last_status", sa.String(20)),
        sa.Column("last_error", sa.Text),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "marketing_google_sync_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("week_start", sa.Date, nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("counts", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error", sa.Text),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_google_sync_runs_week", "marketing_google_sync_runs", ["week_start", "finished_at"])
    op.drop_constraint("ck_asset_metrics_source", "asset_metrics", type_="check")
    op.create_check_constraint("ck_asset_metrics_source", "asset_metrics", _NEW)


def downgrade() -> None:
    op.execute("DELETE FROM asset_metrics WHERE source = 'ga4'")
    op.drop_constraint("ck_asset_metrics_source", "asset_metrics", type_="check")
    op.create_check_constraint("ck_asset_metrics_source", "asset_metrics", _OLD)
    op.drop_table("marketing_google_sync_runs")
    op.drop_table("marketing_google_sync")
