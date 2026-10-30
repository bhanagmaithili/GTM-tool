"""Meeting notes from notetakers: the notes Granola, Gemini, Google Meet, Otter, Fireflies, Fathom, Zoom and the like email
people after a call, filed on the meeting they're from, instead of an AI summary we'd write ourselves.

One row per email in each person's mailbox (every attendee can get a copy); the meeting page shows each set once.
meeting_id is empty when no meeting matched. Downgrade drops the table and the notes in it.

Revision ID: 181
Revises: 180
Create Date: 2026-10-29
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "181"
down_revision = "180"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meeting_notes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("meeting_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("meetings.id", ondelete="SET NULL"), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("message_id", sa.String(512), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False, server_default=""),
        sa.Column("sender", sa.String(320), nullable=False, server_default=""),
        sa.Column("received_at", sa.DateTime(timezone=False), nullable=False),
        sa.Column("text", sa.Text(), nullable=False, server_default=""),
        sa.Column("doc_url", sa.Text(), nullable=True),
        sa.Column("matched_by", sa.String(16), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=False), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("user_id", "message_id", name="uq_meeting_notes_user_message"),
    )
    op.create_index("ix_meeting_notes_meeting", "meeting_notes", ["meeting_id"])
    op.create_index("ix_meeting_notes_unmatched", "meeting_notes", ["user_id", "received_at"], postgresql_where=sa.text("meeting_id IS NULL"))


def downgrade() -> None:
    op.drop_index("ix_meeting_notes_unmatched", table_name="meeting_notes")
    op.drop_index("ix_meeting_notes_meeting", table_name="meeting_notes")
    op.drop_table("meeting_notes")
