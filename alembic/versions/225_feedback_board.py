"""The Feedback board: stages instead of a status, comments and history, who can see, review and approve, the keys its machines use, and its emails.

Feedback already here moves over with nothing lost and nobody told: new and in progress go to Review, done goes to Live, and a
note becomes a comment.

Revision ID: 225
Revises: 224
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "225"
down_revision = "224"
branch_labels = None
depends_on = None

_VIEWERS = ["rakesh@beacon.li", "sarthak@beacon.li", "annie@beacon.li"]
_REVIEWERS = ["rakesh@beacon.li", "sarthak@beacon.li"]
_APPROVERS = ["rakesh@beacon.li"]
VERSION = "v4.2-fb-board"
_NOTES = {
    "ae": "When something you raised through Give feedback goes live, you'll get an email saying what changed and where to see it.",
    "sdr": "When something you raised through Give feedback goes live, you'll get an email saying what changed and where to see it.",
    "admin": "Feedback now runs on a board with Review, Roadmap, Ready for development and Live, for the people named in Settings → Feedback. Nothing goes to development without an approver's click.",
}
_RULES = (
    {
        "key": "feedback_needs_you", "name": "Feedback needs you", "event": "feedback.needs_you", "position": 260, "schedule": {},
        "subject": "Feedback needs you: {title}", "template": "{why}\n\nThey raised: {words}\n\nSolution: {solution}",
    },
    {
        "key": "feedback_live", "name": "Feedback is live", "event": "feedback.live", "position": 270, "schedule": {},
        "subject": "What you raised is live: {title}", "template": "You raised: {words}\n\nWhat changed: {what_changed}\n\nWhere to see it: {where}",
    },
    {
        "key": "feedback_roadmap", "name": "Feedback roadmap, weekly", "event": "feedback.roadmap", "position": 280, "schedule": {"time": "08:00", "timezone": "America/Los_Angeles", "weekday": 0},
        "subject": "{count} on the feedback roadmap", "template": "On the roadmap, waiting for you to pick:\n\n{titles}",
    },
)  # fmt: skip


def _user_fk() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="SET NULL")


def _feedback_fk() -> sa.ForeignKey:
    return sa.ForeignKey("feedback.id", ondelete="SET NULL")


def upgrade() -> None:
    op.add_column("feedback", sa.Column("stage", sa.String(20), nullable=False, server_default="review"))
    op.add_column("feedback", sa.Column("track", sa.String(12), nullable=True))
    op.add_column("feedback", sa.Column("category", sa.String(20), nullable=True))
    op.add_column("feedback", sa.Column("title", sa.String(200), nullable=True))
    op.add_column("feedback", sa.Column("proposed_solution", sa.Text(), nullable=True))
    op.add_column("feedback", sa.Column("approved_solution", sa.Text(), nullable=True))
    op.add_column("feedback", sa.Column("approved_by_id", UUID(as_uuid=True), _user_fk(), nullable=True))
    op.add_column("feedback", sa.Column("approved_at", sa.DateTime(), nullable=True))
    op.add_column("feedback", sa.Column("due_at", sa.DateTime(), nullable=True))
    op.add_column("feedback", sa.Column("suggested_duplicate_of_id", UUID(as_uuid=True), _feedback_fk(), nullable=True))
    op.add_column("feedback", sa.Column("suggested_duplicate_reason", sa.Text(), nullable=True))
    op.add_column("feedback", sa.Column("duplicate_of_id", UUID(as_uuid=True), _feedback_fk(), nullable=True))
    op.add_column("feedback", sa.Column("branch", sa.String(200), nullable=True))
    op.add_column("feedback", sa.Column("commit_sha", sa.String(64), nullable=True))
    op.add_column("feedback", sa.Column("what_changed", sa.Text(), nullable=True))
    op.add_column("feedback", sa.Column("where_to_check", sa.Text(), nullable=True))
    op.add_column("feedback", sa.Column("blocked_question", sa.Text(), nullable=True))
    op.add_column("feedback", sa.Column("built_at", sa.DateTime(), nullable=True))
    op.add_column("feedback", sa.Column("live_at", sa.DateTime(), nullable=True))
    op.add_column("feedback", sa.Column("live_sha", sa.String(64), nullable=True))
    op.add_column("feedback", sa.Column("ai_read_at", sa.DateTime(), nullable=True))
    op.create_table(
        "feedback_activity",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("feedback_id", UUID(as_uuid=True), sa.ForeignKey("feedback.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("actor_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("actor_label", sa.String(40), nullable=True),
        sa.Column("from_stage", sa.String(20), nullable=True),
        sa.Column("to_stage", sa.String(20), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("steers", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_feedback_activity_feedback", "feedback_activity", ["feedback_id", "created_at"])
    op.create_table(
        "feedback_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("viewers", JSONB(), nullable=False, server_default="[]"),
        sa.Column("reviewers", JSONB(), nullable=False, server_default="[]"),
        sa.Column("approvers", JSONB(), nullable=False, server_default="[]"),
        sa.Column("ai_read_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.create_table(
        "feedback_keys",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("scope", sa.String(8), nullable=False),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("key_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by_id", UUID(as_uuid=True), _user_fk(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("last_used_at", sa.DateTime(), nullable=True),
        sa.Column("revoked_at", sa.DateTime(), nullable=True),
    )
    connection = op.get_bind()
    connection.execute(
        sa.text("INSERT INTO feedback_activity (id, feedback_id, kind, actor_id, body, created_at) SELECT gen_random_uuid(), id, 'comment', handled_by_id, note, COALESCE(handled_at, created_at) FROM feedback WHERE note IS NOT NULL")
    )
    connection.execute(sa.text("UPDATE feedback SET stage = 'live', live_at = COALESCE(handled_at, created_at) WHERE status = 'done'"))
    op.drop_index("ix_feedback_status", table_name="feedback")
    op.drop_column("feedback", "status")
    op.drop_column("feedback", "note")
    op.drop_column("feedback", "handled_by_id")
    op.drop_column("feedback", "handled_at")
    op.create_index("ix_feedback_stage", "feedback", ["stage", "created_at"])
    op.create_index("ix_feedback_duplicate_of", "feedback", ["duplicate_of_id"])
    connection.execute(
        sa.text("INSERT INTO feedback_settings (id, viewers, reviewers, approvers) VALUES (1, CAST(:viewers AS jsonb), CAST(:reviewers AS jsonb), CAST(:approvers AS jsonb))"),
        {"viewers": json.dumps(_VIEWERS), "reviewers": json.dumps(_REVIEWERS), "approvers": json.dumps(_APPROVERS)},
    )
    for rule in _RULES:
        connection.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
                "VALUES (:id, :key, :name, :event, :position, true, CAST(:recipients AS jsonb), CAST(:schedule AS jsonb), 0, :subject, :template) ON CONFLICT DO NOTHING"
            ),
            {**rule, "id": uuid.uuid4(), "recipients": json.dumps({"owner": True}), "schedule": json.dumps(rule["schedule"])},
        )
    connection.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The Feedback board', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    connection = op.get_bind()
    keys = [rule["key"] for rule in _RULES]
    connection.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    connection.execute(sa.text("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key = ANY(:keys))"), {"keys": keys})
    connection.execute(sa.text("DELETE FROM notification_rules WHERE key = ANY(:keys)"), {"keys": keys})
    connection.execute(sa.text("DELETE FROM notifications WHERE type = 'feedback_needs_you'"))
    op.add_column("feedback", sa.Column("status", sa.String(16), nullable=False, server_default="new"))
    op.add_column("feedback", sa.Column("note", sa.Text(), nullable=True))
    op.add_column("feedback", sa.Column("handled_by_id", UUID(as_uuid=True), _user_fk(), nullable=True))
    op.add_column("feedback", sa.Column("handled_at", sa.DateTime(), nullable=True))
    connection.execute(sa.text("UPDATE feedback SET status = CASE WHEN stage = 'review' THEN 'new' WHEN stage IN ('live', 'ignored', 'duplicate') THEN 'done' ELSE 'in_progress' END"))
    # The newest comment comes back as the note. Older comments and the history go with their table.
    connection.execute(
        sa.text(
            "UPDATE feedback f SET note = a.body, handled_by_id = a.actor_id, handled_at = a.created_at FROM "
            "(SELECT DISTINCT ON (feedback_id) feedback_id, body, actor_id, created_at FROM feedback_activity WHERE kind = 'comment' ORDER BY feedback_id, created_at DESC) a WHERE a.feedback_id = f.id"
        )
    )
    op.drop_table("feedback_keys")
    op.drop_table("feedback_settings")
    op.drop_table("feedback_activity")
    op.drop_index("ix_feedback_duplicate_of", table_name="feedback")
    op.drop_index("ix_feedback_stage", table_name="feedback")
    for column in ("ai_read_at", "live_sha", "live_at", "built_at", "blocked_question", "where_to_check", "what_changed", "commit_sha", "branch", "duplicate_of_id", "suggested_duplicate_reason", "suggested_duplicate_of_id", "due_at", "approved_at", "approved_by_id", "approved_solution", "proposed_solution", "title", "category", "track", "stage"):
        op.drop_column("feedback", column)
    op.create_index("ix_feedback_status", "feedback", ["status"])
