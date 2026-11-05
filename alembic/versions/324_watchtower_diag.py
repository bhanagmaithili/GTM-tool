"""Watchtower diagnostics: the events a rep's Watchtower reports, and the version it runs (Rakesh, 5 Nov: the next pause must be explainable).

Revision ID: 324
Revises: 320
Create Date: 2026-11-05

Only the page type, a result word and a short detail are kept, never message or post content; 30 days, purged by the nightly job.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "324"
down_revision = "320"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_watchtower_diag",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("page", sa.String(40), nullable=True),
        sa.Column("result", sa.String(40), nullable=True),
        sa.Column("detail", sa.String(120), nullable=True),
        sa.Column("v", sa.String(16), nullable=True),
        sa.Column("version", sa.String(16), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_linkedin_watchtower_diag_rep_at", "linkedin_watchtower_diag", ["rep_user_id", "at"])
    op.create_index("ix_linkedin_watchtower_diag_created", "linkedin_watchtower_diag", ["created_at"])
    op.add_column("linkedin_send_rep", sa.Column("watchtower_version", sa.String(16), nullable=True))
    # Verify items are served at most once in 6 hours, and four times without an answer.
    op.add_column("linkedin_verify_check", sa.Column("last_served_at", sa.DateTime(), nullable=True))
    op.add_column("linkedin_verify_check", sa.Column("served", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("linkedin_verify_check", "served")
    op.drop_column("linkedin_verify_check", "last_served_at")
    op.drop_column("linkedin_send_rep", "watchtower_version")
    op.drop_index("ix_linkedin_watchtower_diag_created", table_name="linkedin_watchtower_diag")
    op.drop_index("ix_linkedin_watchtower_diag_rep_at", table_name="linkedin_watchtower_diag")
    op.drop_table("linkedin_watchtower_diag")
