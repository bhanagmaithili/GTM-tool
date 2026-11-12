"""LinkedIn matching: addresses learned from reads, and name matches for a rep to confirm (12 Nov 2026).

Revision ID: 422
Revises: 420
Create Date: 2026-11-12

New tables only, empty on creation. Addresses and ids only, never names or text from LinkedIn. Number provisional (CRM Agent / Build assigns).
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "422"
down_revision = "420"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_learned_address",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("address_key", sa.Text(), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ux_linkedin_learned_rep_address", "linkedin_learned_address", ["rep_user_id", "address_key"], unique=True)
    op.create_index("ix_linkedin_learned_contact", "linkedin_learned_address", ["contact_id"])
    op.create_table(
        "linkedin_suggestion",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), nullable=False),
        sa.Column("address_key", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("seen_on", sa.Date(), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="pending"),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ux_linkedin_suggestion_rep_contact_address", "linkedin_suggestion", ["rep_user_id", "contact_id", "address_key"], unique=True)
    op.create_index("ix_linkedin_suggestion_rep_status", "linkedin_suggestion", ["rep_user_id", "status"])


def downgrade() -> None:
    op.drop_index("ix_linkedin_suggestion_rep_status", table_name="linkedin_suggestion")
    op.drop_index("ux_linkedin_suggestion_rep_contact_address", table_name="linkedin_suggestion")
    op.drop_table("linkedin_suggestion")
    op.drop_index("ix_linkedin_learned_contact", table_name="linkedin_learned_address")
    op.drop_index("ux_linkedin_learned_rep_address", table_name="linkedin_learned_address")
    op.drop_table("linkedin_learned_address")
