"""Give feedback: its table, the rule that tells Rakesh, Sarthak and Annie, and the What's new note.

The rule's list of people also decides who sees the Feedback page, so it's data they can change in Settings → Notifications.

Revision ID: 223
Revises: 222
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "223"
down_revision = "222"
branch_labels = None
depends_on = None

_PEOPLE = ["rakesh@beacon.li", "sarthak@beacon.li", "annie@beacon.li"]
VERSION = "v4.1-feedback"
_NOTES = {
    "ae": "If something's wrong or missing, press Give feedback at the bottom of the sidebar. Type it or record a voice note, from any page. It goes straight to Rakesh, Sarthak and Annie.",
    "sdr": "If something's wrong or missing, press Give feedback at the bottom of the sidebar. Type it or record a voice note, from any page. It goes straight to Rakesh, Sarthak and Annie.",
    "admin": "Give feedback is at the bottom of the sidebar for everyone, typed or as a voice note. It tells Rakesh, Sarthak and Annie, who work through it on the Feedback page. Who that is comes from the Feedback received rule in Settings → Notifications.",
}
_SIMULATIONS = {"rep-give-feedback": ["ae", "sdr", "admin"]}


def _user_fk() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="SET NULL")


def upgrade() -> None:
    op.create_table(
        "feedback",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("sender_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("viewing_as_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("page", sa.String(500), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("audio_id", UUID(as_uuid=True), sa.ForeignKey("sourcing_comment_audio.id", ondelete="SET NULL"), nullable=True),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column("transcript_status", sa.String(8), nullable=True),
        sa.Column("transcript_error", sa.Text(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="new"),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("handled_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("handled_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_feedback_created_at", "feedback", ["created_at"])
    op.create_index("ix_feedback_status", "feedback", ["status"])
    connection = op.get_bind()
    connection.execute(
        sa.text(
            "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
            "VALUES (:id, 'feedback_received', 'Feedback received', 'feedback.received', 250, true, CAST(:recipients AS jsonb), '{}'::jsonb, 0, :subject, :template) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "recipients": json.dumps({"emails": _PEOPLE}), "subject": "Feedback from {person}", "template": "{person} sent this from {page}\n\n{words}"},
    )
    connection.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Give feedback', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    connection.execute(sa.text("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = 'feedback_received')"))
    connection.execute(sa.text("DELETE FROM notification_rules WHERE key = 'feedback_received'"))
    connection.execute(sa.text("DELETE FROM notifications WHERE type = 'feedback_received'"))
    op.drop_table("feedback")
