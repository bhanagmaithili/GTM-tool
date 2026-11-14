"""Held text for a by-name match: what they wrote waits for the rep's answer to "Is this them?" (R20, 14 Nov).

Revision ID: 482
Revises: 481
Create Date: 2026-11-14

One row per held message, tied to the open suggestion (delete cascade), with the rep, created_at and expires_at. Placeholder number: Build renumbers in landing order.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "482"
down_revision = "481"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_held_message",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("suggestion_id", UUID(as_uuid=True), sa.ForeignKey("linkedin_suggestion.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rep_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(60), nullable=False),
        sa.Column("text", sa.String(4000), nullable=False),
        sa.Column("text_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_linkedin_held_message_suggestion", "linkedin_held_message", ["suggestion_id"])
    op.create_index("ix_linkedin_held_message_expires", "linkedin_held_message", ["expires_at"])
    op.create_index("ux_linkedin_held_message_text", "linkedin_held_message", ["suggestion_id", "text_hash"], unique=True)


def downgrade() -> None:
    op.drop_index("ux_linkedin_held_message_text", table_name="linkedin_held_message")
    op.drop_index("ix_linkedin_held_message_expires", table_name="linkedin_held_message")
    op.drop_index("ix_linkedin_held_message_suggestion", table_name="linkedin_held_message")
    op.drop_table("linkedin_held_message")
