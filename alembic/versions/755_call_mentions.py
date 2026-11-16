"""Call mentions: the topic, competitor and question each meeting raised, for the intelligence agent (X-8).

Revision ID: 755
Revises: 721
Create Date: 2026-11-17

One new table, call_mentions. Nothing is loaded here: it is filled from what meetings already store, by rules, when asked. Only short topic,
competitor and question strings are kept. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "755"
down_revision = "721"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "call_mentions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("meeting_id", sa.Uuid(), sa.ForeignKey("meetings.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_id", sa.Uuid(), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("topic", sa.String(64), nullable=False, server_default=""),
        sa.Column("competitor", sa.String(120), nullable=False, server_default=""),
        sa.Column("question", sa.Text(), nullable=False, server_default=""),
        sa.Column("meeting_at", sa.DateTime(), nullable=True),
        sa.Column("extracted_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("meeting_id", "topic", "competitor", "question", name="uq_call_mentions_key"),
    )
    op.create_index("ix_call_mentions_meeting_at", "call_mentions", ["meeting_at"])


def downgrade() -> None:
    op.drop_index("ix_call_mentions_meeting_at", table_name="call_mentions")
    op.drop_table("call_mentions")
