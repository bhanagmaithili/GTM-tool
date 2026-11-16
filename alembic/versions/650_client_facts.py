"""Approved client facts (P-27, item 27): a number or claim per customer with its source and approval, and its change log.

Revision ID: 650
Revises: 649
Create Date: 2026-11-16

Provisional number and parent: Build renumbers it onto the train. New tables only, no existing row is touched; nothing is backfilled.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "650"
down_revision = "649"
branch_labels = None
depends_on = None


def _user() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="SET NULL")


def upgrade() -> None:
    op.create_table(
        "client_facts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="number"),
        sa.Column("claim", sa.String(500), nullable=False),
        sa.Column("value", sa.String(200)),
        sa.Column("source_url", sa.Text),
        sa.Column("status", sa.String(16), nullable=False, server_default="draft"),
        sa.Column("approver_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("approved_by_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("approved_at", sa.DateTime),
        sa.Column("expires_on", sa.Date),
        sa.Column("notes", sa.Text),
        sa.Column("created_by_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_client_facts_account", "client_facts", ["account_id", "status"])
    op.create_table(
        "client_fact_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("fact_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("client_facts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("by_id", postgresql.UUID(as_uuid=True), _user()),
        sa.Column("body", sa.Text),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_client_fact_events_fact", "client_fact_events", ["fact_id", "created_at"])


def downgrade() -> None:
    op.drop_table("client_fact_events")
    op.drop_table("client_facts")
