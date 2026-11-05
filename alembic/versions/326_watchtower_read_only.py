"""Watchtower 0.3.9 reads the rep's own screen instead of sending: what it saw, where it saw it, and when (Rakesh, 5 Nov).

Revision ID: 326
Revises: 325
Create Date: 2026-11-05

* linkedin_confirmation: one row each time Watchtower's reading confirmed a connect or message step (observed, sweep, verify, monitor), so
  Annie sees a per-rep daily and weekly count. No text, only who, which step kind, the source and when.
* linkedin_send_rep: when its Watchtower was last heard from (any call), when its monitor and its sent-invitations read last arrived, and
  how many of its sent invitations it read.
* outreach_draft.linkedin_clicked_at / linkedin_confirmed_at: the rep opened LinkedIn from the step ("waiting for LinkedIn"), and Watchtower
  confirmed it. (The open verify checks already have their index, from 257.)
* contacts.linkedin_thread_url / linkedin_thread_rep_id: the LinkedIn conversation with a prospect, from the monitor, so Open link lands in it.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "326"
down_revision = "325"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "linkedin_confirmation",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("rep_user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_linkedin_confirmation_rep_at", "linkedin_confirmation", ["rep_user_id", "at"])
    op.add_column("linkedin_send_rep", sa.Column("watchtower_seen_at", sa.DateTime(), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("monitor_last_at", sa.DateTime(), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("sweep_last_at", sa.DateTime(), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("sweep_total", sa.Integer(), nullable=True))
    op.add_column("linkedin_send_rep", sa.Column("sweep_read_count", sa.Integer(), nullable=True))
    op.add_column("outreach_draft", sa.Column("linkedin_clicked_at", sa.DateTime(), nullable=True))
    op.add_column("outreach_draft", sa.Column("linkedin_confirmed_at", sa.DateTime(), nullable=True))
    op.add_column("contacts", sa.Column("linkedin_thread_url", sa.Text(), nullable=True))
    op.add_column("contacts", sa.Column("linkedin_thread_rep_id", UUID(as_uuid=True), nullable=True))


def downgrade() -> None:
    op.drop_column("outreach_draft", "linkedin_confirmed_at")
    op.drop_column("outreach_draft", "linkedin_clicked_at")
    op.drop_column("contacts", "linkedin_thread_rep_id")
    op.drop_column("contacts", "linkedin_thread_url")
    for column in ("sweep_read_count", "sweep_total", "sweep_last_at", "monitor_last_at", "watchtower_seen_at"):
        op.drop_column("linkedin_send_rep", column)
    op.drop_index("ix_linkedin_confirmation_rep_at", table_name="linkedin_confirmation")
    op.drop_table("linkedin_confirmation")
