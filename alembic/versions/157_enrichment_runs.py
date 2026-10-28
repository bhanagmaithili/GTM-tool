"""Enrichment runs: one row per enrichment of an account, with status and outcome.

The UI polls a run until it finishes; failed runs keep their error so they
can be retried and inspected.

Revision ID: 157
Revises: 156
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "157"
down_revision = "156"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "enrichment_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "account_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("companies.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(), nullable=False, server_default="queued"),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("requested_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("fields_updated", postgresql.ARRAY(sa.String()), nullable=False, server_default="{}"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('queued', 'running', 'succeeded', 'failed')", name="ck_enrichment_runs_status"
        ),
    )
    op.create_index("ix_enrichment_runs_account", "enrichment_runs", ["account_id", sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_index("ix_enrichment_runs_account", table_name="enrichment_runs")
    op.drop_table("enrichment_runs")
