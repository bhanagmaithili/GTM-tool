"""Tool connections (X-1): one row per connected tool and a run log. Everything off by default.

Revision ID: 734
Revises: 733
Create Date: 2026-11-17

The number is a placeholder until Build renumbers it onto its train. Nothing is switched on and nothing calls a tool.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "734"
down_revision = "733"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_tool_connections",
        sa.Column("tool", sa.String(40), primary_key=True),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("secrets", sa.Text),
        sa.Column("settings", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        sa.Column("last_period", sa.Date),
        sa.Column("last_status", sa.String(20)),
        sa.Column("last_error", sa.Text),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "marketing_tool_sync_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("tool", sa.String(40), nullable=False),
        sa.Column("period", sa.Date, nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("counts", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("error", sa.Text),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_tool_sync_runs_tool", "marketing_tool_sync_runs", ["tool", "finished_at"])


def downgrade() -> None:
    op.drop_table("marketing_tool_sync_runs")
    op.drop_table("marketing_tool_connections")
