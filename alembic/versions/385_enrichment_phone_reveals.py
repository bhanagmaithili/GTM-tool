"""Apollo phone reveals waiting for their webhook.

Revision ID: 385
Revises: 384
Create Date: 2026-11-10

One row per request to Apollo for a person's mobile number. Apollo answers later, by a POST to the CRM, so the row waits as pending until it does. Number from Deploy.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "385"
down_revision = "384"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "enrichment_phone_reveals",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("apollo_person_id", sa.String(64), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("requested_at", sa.DateTime(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("enrichment_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("triggered_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_enrichment_phone_reveals_contact_id", "enrichment_phone_reveals", ["contact_id"])
    op.create_index("ix_enrichment_phone_reveals_apollo_person_id", "enrichment_phone_reveals", ["apollo_person_id"])


def downgrade() -> None:
    op.drop_table("enrichment_phone_reveals")
