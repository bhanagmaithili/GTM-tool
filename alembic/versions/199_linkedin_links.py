"""What each rep's relationship is with each contact on LinkedIn (spec 31.12), and each rep's HeyReach sender.

Revision ID: 199
Revises: 198
Create Date: 2026-10-31
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "199"
down_revision = "198"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("heyreach_sender_id", sa.String(64), nullable=True))
    op.add_column("migration_settings", sa.Column("heyreach_key_sealed", sa.Text(), nullable=True))
    op.create_table(
        "contact_linkedin_link",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("connected_at", sa.DateTime(), nullable=True),
        sa.Column("last_message_at", sa.DateTime(), nullable=True),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("contact_id", "user_id", name="uq_contact_linkedin_link"),
        sa.CheckConstraint("status IN ('none', 'pending', 'connected', 'messaged', 'replied', 'unknown')", name="ck_contact_linkedin_link_status"),
        sa.CheckConstraint("source IN ('heyreach', 'manual_log', 'import')", name="ck_contact_linkedin_link_source"),
    )
    op.create_index("ix_contact_linkedin_link_user", "contact_linkedin_link", ["user_id"])


def downgrade() -> None:
    op.drop_table("contact_linkedin_link")
    op.drop_column("migration_settings", "heyreach_key_sealed")
    op.drop_column("users", "heyreach_sender_id")
