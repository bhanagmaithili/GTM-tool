"""LinkedIn reads kept per matched prospect: a pending invitation or a connection, with its day (12 Nov 2026).

Revision ID: 419
Revises: 416
Create Date: 2026-11-12

A new table only, empty on creation. Number and parent from CRM Agent / Build.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "419"
down_revision = "416"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_seen",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("event_on", sa.Date(), nullable=True),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("first_seen_at", sa.DateTime(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ux_linkedin_seen_rep_contact_kind", "linkedin_seen", ["rep_user_id", "contact_id", "kind"], unique=True)
    op.create_index("ix_linkedin_seen_contact", "linkedin_seen", ["contact_id"])


def downgrade() -> None:
    op.drop_index("ix_linkedin_seen_contact", table_name="linkedin_seen")
    op.drop_index("ux_linkedin_seen_rep_contact_kind", table_name="linkedin_seen")
    op.drop_table("linkedin_seen")
