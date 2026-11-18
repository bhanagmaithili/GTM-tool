"""Newsletters (row 18): the delivery settings of each newsletter (its own Brevo list and sender), tied to its content sequence.

Revision ID: 879
Revises: 878
Create Date: 2026-11-18

One new empty table; nothing is seeded, no slot changes, nothing is sent. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "879"
down_revision = "878"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "content_newsletters",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("sequence_id", sa.Uuid(), sa.ForeignKey("content_sequences.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("list_id", sa.Integer(), nullable=True),
        sa.Column("sender_name", sa.String(200), nullable=True),
        sa.Column("sender_email", sa.String(320), nullable=True),
        sa.Column("reply_to", sa.String(320), nullable=True),
        sa.Column("test_addresses", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("reply_mailbox", sa.String(320), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("content_newsletters")
