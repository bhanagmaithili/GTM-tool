"""The owner is told when their paused inbox, or their LinkedIn sending, is resumed, and by whom (12 Nov).

Revision ID: 447
Revises: 446
Create Date: 2026-11-12

Rakesh, 12 Nov: people hear when an outreach inbox pauses; when an admin resumes it the inbox's owner must hear too, with who resumed it,
through the same channels as the pause alert. The same for LinkedIn's End pause.

No schema change. Data written: two notification rules (Settings > Notifications), each copied from its pause alert's rule as it stands
now (on or off, email or not, who gets it, the chat space), so the resumed notice goes where the pause alert goes. With no pause rule to
copy, it goes to the owner by email. And a What's new row. Number taken as the next after 446; Build renumbers if taken.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "447"
down_revision = "446"
branch_labels = None
depends_on = None

VERSION = "v5.03-resumed"
_RULES = (
    ("inbox_resumed", "Outreach inbox resumed", "outreach.inbox_resumed", "inbox_paused", 141, "Your inbox {inbox} is resumed, by {by}",
     "Your outreach inbox {inbox} is resumed, by {by}.\nIt can send campaign email again. What happened before the pause does not count against it.\n{url}",
     "Outreach inbox resumed: {inbox} ({rep}), by {by}. {url}"),
    ("linkedin_resumed", "LinkedIn sending resumed", "linkedin.resumed", "linkedin_paused", 146, "Your LinkedIn sending is resumed, by {by}",
     "LinkedIn sending for {rep} is resumed, by {by}.\nWatchtower sends approved LinkedIn steps again.\n{url}",
     "LinkedIn sending resumed for {rep}, by {by}. {url}"),
)
_REP = (
    "When an admin resumes your paused outreach inbox, you are now told: Your inbox is resumed, with the address and who resumed it. "
    "It comes as a bell and the same way the pause alert reached you. The same when someone ends your LinkedIn pause early."
)
_ADMIN = _REP + " Settings, Notifications has two new rules, Outreach inbox resumed and LinkedIn sending resumed, set up like their pause alerts; change them there."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-inbox-resumed": ["ae", "sdr", "partner"], "admin-inbox-resumed": ["admin"]}


def upgrade() -> None:
    bind = op.get_bind()
    for key, name, event, like, position, subject, email, chat in _RULES:
        values = {"id": uuid.uuid4(), "key": key, "name": name, "event": event, "like": like, "position": position, "subject": subject, "email": email, "chat": chat}
        copied = bind.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, enabled, position, exclusive, filters, chat_space_id, send_email, recipients, tags, timing, schedule, dedupe_hours, chat_template, email_subject, email_template) "
                "SELECT :id, :key, :name, :event, enabled, :position, false, CAST('{}' AS jsonb), chat_space_id, send_email, recipients, tags, 'instant', CAST('{}' AS jsonb), 0, :chat, :subject, :email "
                "FROM notification_rules WHERE key = :like AND NOT EXISTS (SELECT 1 FROM notification_rules WHERE key = :key) LIMIT 1"
            ),
            values,
        )
        if not copied.rowcount:
            bind.execute(
                sa.text(
                    "INSERT INTO notification_rules (id, key, name, event, enabled, position, send_email, recipients, schedule, dedupe_hours, chat_template, email_subject, email_template) "
                    "SELECT :id, :key, :name, :event, true, :position, true, CAST(:recipients AS jsonb), CAST('{}' AS jsonb), 0, :chat, :subject, :email "
                    "WHERE NOT EXISTS (SELECT 1 FROM notification_rules WHERE key = :key)"
                ),
                {**{name_: value for name_, value in values.items() if name_ != "like"}, "recipients": json.dumps({"owner": True})},
            )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "You are told when your inbox is resumed, and by whom", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM notification_rules WHERE key IN ('inbox_resumed', 'linkedin_resumed')"))
