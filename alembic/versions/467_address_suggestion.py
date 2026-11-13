"""The LinkedIn address finder in Review & send: a table of what it suggested (14 Nov).

Revision ID: 467
Revises: 466
Create Date: 2026-11-14

Rakesh, 14 Nov: a LinkedIn step whose prospect has no address gets a Find their LinkedIn button (on click only). One row per billed find, so a repeated click is not billed
again and the day's caps (25 a rep, 300 for the workspace) are counted from it. Nothing existing changes.
Number 467 is a placeholder after the work-time-zone pair (465, 466); Build renumbers and re-parents it in landing order.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "467"
down_revision = "466"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "outreach_address_suggestion",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("requested_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("url", sa.String(500), nullable=True),
        sa.Column("via", sa.String(8), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("answered_at", sa.DateTime(), nullable=True),
    )
    op.create_index("ix_outreach_address_suggestion_contact_id", "outreach_address_suggestion", ["contact_id"])
    op.create_index("ix_outreach_address_suggestion_created_at", "outreach_address_suggestion", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_outreach_address_suggestion_created_at", table_name="outreach_address_suggestion")
    op.drop_index("ix_outreach_address_suggestion_contact_id", table_name="outreach_address_suggestion")
    op.drop_table("outreach_address_suggestion")
