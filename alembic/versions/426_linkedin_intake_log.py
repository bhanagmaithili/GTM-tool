"""Watchtower intake log and its archive (12 Nov 2026).

Revision ID: 426
Revises: 423
Create Date: 2026-11-12

New tables only, empty on creation. Number from CRM Agent; the parent is this base's head and Build re-parents it when it lands.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "426"
down_revision = "423"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_intake_log",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("rep_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("client_version", sa.String(32), nullable=True),
        sa.Column("endpoint", sa.String(24), nullable=False),
        sa.Column("list_kind", sa.String(16), nullable=True),
        sa.Column("request_id", UUID(as_uuid=True), nullable=False),
        sa.Column("row_index", sa.Integer(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("verdict", sa.String(16), nullable=False),
        sa.Column("verdict_detail", sa.String(60), nullable=True),
        sa.Column("contact_id", UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_linkedin_intake_log_rep_received", "linkedin_intake_log", ["rep_user_id", "received_at"])
    op.create_index("ix_linkedin_intake_log_received", "linkedin_intake_log", ["received_at"])
    op.create_table(
        "linkedin_intake_archive",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=False),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_linkedin_intake_archive_created", "linkedin_intake_archive", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_linkedin_intake_archive_created", table_name="linkedin_intake_archive")
    op.drop_table("linkedin_intake_archive")
    op.drop_index("ix_linkedin_intake_log_received", table_name="linkedin_intake_log")
    op.drop_index("ix_linkedin_intake_log_rep_received", table_name="linkedin_intake_log")
    op.drop_table("linkedin_intake_log")
