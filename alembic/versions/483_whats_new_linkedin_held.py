"""What's new: what a not-yet-confirmed LinkedIn person wrote waits on the Is this them? card, up to 14 days (14 Nov).

Revision ID: 483
Revises: 482
Create Date: 2026-11-14

No schema change: a What's new row only. 475 (the held-text table) is the previous placeholder number; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "483"
down_revision = "482"
branch_labels = None
depends_on = None

VERSION = "v5.15-liheld"
_NOTE = "When a LinkedIn conversation matches one of your people only by name, Watchtower asks Is this them?. While that question is open, what they wrote is kept on the card (What they wrote) so you can tell who it is. It is kept for up to 14 days until you answer, and only you can see it. Yes saves it to their timeline as their reply and teaches the CRM the address; No deletes it. If you never answer, it is deleted after 14 days and nothing is kept."
_ADMIN = "What is stored: for a LinkedIn conversation matched to a prospect only by name, the messages the other person wrote (text up to 4000 characters, at most 10 per question) are held in a separate table for the rep who read them, up to 14 days after the last one (never more than 21 days after the question opened). They are not in activities, the timeline, the intake log, notifications or the reply agent, and nobody else, admins included, sees them. Yes moves them to the prospect's timeline as replies; No, or any other end of the question, deletes them; a daily sweep deletes expired ones."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _ADMIN}
_SIMULATIONS = {"rep-linkedin-held-text": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'What they wrote waits for your answer', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
