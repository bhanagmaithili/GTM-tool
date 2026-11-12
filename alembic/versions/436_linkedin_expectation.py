"""The closed loop between the CRM page and Watchtower: the expectation ledger.

Revision ID: 436
Revises: 435
Create Date: 2026-11-12

One new table, empty on deploy, no data written. One live expectation per step (unique partial index).
Number and parent from CRM Agent: Build re-parents.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "436"
down_revision = "435"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_expectation",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("draft_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rep_user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("address_key", sa.Text(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("acked_at", sa.DateTime(), nullable=True),
        sa.Column("observed_at", sa.DateTime(), nullable=True),
        sa.Column("observed_source", sa.String(24), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("closed_at", sa.DateTime(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_linkedin_expectation_draft_id", "linkedin_expectation", ["draft_id"])
    op.create_index("ux_linkedin_expectation_live", "linkedin_expectation", ["draft_id"], unique=True, postgresql_where=sa.text("status in ('sent','acked','observed')"))


def downgrade() -> None:
    op.drop_index("ux_linkedin_expectation_live", table_name="linkedin_expectation")
    op.drop_index("ix_linkedin_expectation_draft_id", table_name="linkedin_expectation")
    op.drop_table("linkedin_expectation")
