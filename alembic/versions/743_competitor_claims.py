"""Competitor claims library: a statement about a competitor with its source, expiry and approval, and its change log.

Revision ID: 743
Revises: 742
Create Date: 2026-11-17

New tables only; nothing existing changes. The number is a placeholder until Build renumbers it onto its train (it follows 731, the tip of the brief chain).
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "743"
down_revision = "742"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "competitor_claims",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("competitor", sa.String(200), nullable=False),
        sa.Column("claim", sa.String(500), nullable=False),
        sa.Column("source_url", sa.Text()),
        sa.Column("evidence", sa.Text()),
        sa.Column("seen_on", sa.Date(), nullable=False),
        sa.Column("expires_on", sa.Date(), nullable=False),
        sa.Column("external_id", sa.String(60)),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("approved_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("approved_at", sa.DateTime()),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_competitor_claims_competitor", "competitor_claims", ["competitor", "status"])
    op.create_index("uq_competitor_claims_external_id", "competitor_claims", ["external_id"], unique=True, postgresql_where=sa.text("external_id IS NOT NULL"))
    op.create_table(
        "competitor_claim_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("claim_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("competitor_claims.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("body", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_competitor_claim_events_claim", "competitor_claim_events", ["claim_id", "created_at"])


def downgrade() -> None:
    op.drop_table("competitor_claim_events")
    op.drop_table("competitor_claims")
