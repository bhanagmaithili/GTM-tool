"""What's new: LinkedIn replies you get are recorded on the person's timeline (14 Nov).

Revision ID: 481
Revises: 480
Create Date: 2026-11-14

No schema change: a What's new row only. 473 is the train head at the time (placeholder number); Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "481"
down_revision = "480"
branch_labels = None
depends_on = None

VERSION = "v5.15-lireplies"
_NOTE = "When someone you have messaged on LinkedIn writes back and Watchtower reads it in your Messaging, the reply now appears on their timeline, on the day LinkedIn shows, and counts as a response in Analytics. This works when Watchtower knows exactly who they are: their LinkedIn page address, or an address you confirmed (for example by opening their profile, or answering Yes to Is this them?). A reply is recorded once however often it is read, it stops their campaign as an email reply does, and it is not credited to you or to anyone."
_ADMIN = "What is stored: for a LinkedIn conversation matched to a prospect by exact address, each message the PROSPECT wrote back is kept as a reply on their timeline (the text up to 4000 characters, its day and the rep whose Watchtower read it). It has the same retention and visibility as an email reply: everyone who can see that prospect's activity sees it, and it goes when the prospect is deleted. Not stored: messages in conversations that are not a prospect, group chats, and message text in the intake log, notifications or Slack. A conversation matched only by name stores nothing in this release. What the rep sent from LinkedIn is kept on the timeline as before."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _ADMIN}
_SIMULATIONS = {"rep-linkedin-replies-exact": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn replies are recorded', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
