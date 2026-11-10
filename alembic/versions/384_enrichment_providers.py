"""Which provider fills which contact field, and what each provider call spent.

Revision ID: 384
Revises: 383
Create Date: 2026-11-10

``enrichment_settings`` is one row (the provider order per field, defaults in code). ``enrichment_provider_calls`` has one row per provider call per field, with the
provider's own credits, so the spend per provider can be read. Number from Deploy.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "384"
down_revision = "383"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "enrichment_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_order", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_table(
        "enrichment_provider_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("field", sa.String(24), nullable=False),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("triggered_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_enrichment_provider_calls_at", "enrichment_provider_calls", ["at"])
    op.create_index("ix_enrichment_provider_calls_contact_id", "enrichment_provider_calls", ["contact_id"])


def downgrade() -> None:
    op.drop_table("enrichment_provider_calls")
    op.drop_table("enrichment_settings")
