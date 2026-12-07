"""Email replies: each reply the CRM read to an email it sent, sorted into a bounce, an automatic reply or a real reply, and what was done about it.

Revision ID: 923
Revises: 922
Create Date: 2026-12-04

Additive and reversible: one new table. It changes no lead and sends nothing by itself.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "923"
down_revision = "922"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "email_replies",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("message_id", sa.String(300), nullable=False, unique=True),
        sa.Column("thread_id", sa.String(200)),
        sa.Column("mailbox_kind", sa.String(8), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("from_email", sa.String(320), nullable=False),
        sa.Column("subject", sa.Text()),
        sa.Column("answered_subject", sa.Text()),
        sa.Column("preview", sa.Text()),
        sa.Column("body", sa.Text()),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("verdict", sa.String(8), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("label", sa.String(20)),
        sa.Column("original_label", sa.String(20)),
        sa.Column("labelled_by", sa.String(8)),
        sa.Column("confidence", sa.Integer()),
        sa.Column("basis", sa.Text()),
        sa.Column("away_until", sa.Date()),
        sa.Column("state", sa.String(10), nullable=False, server_default="placed"),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="SET NULL")),
        sa.Column("decided_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("decided_at", sa.DateTime()),
        sa.Column("reason", sa.Text()),
        sa.Column("note", sa.Text()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_email_replies_state_owner", "email_replies", ["state", "owner_id"])
    op.create_index("ix_email_replies_from", "email_replies", ["from_email"])


def downgrade() -> None:
    op.drop_index("ix_email_replies_from", table_name="email_replies")
    op.drop_index("ix_email_replies_state_owner", table_name="email_replies")
    op.drop_table("email_replies")
