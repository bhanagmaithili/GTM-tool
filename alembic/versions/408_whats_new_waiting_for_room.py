"""What's new: Waiting for room only means room, with a reason for everyone else and a line on what the room comes to (12 Nov).

Revision ID: 408
Revises: 407
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "408"
down_revision = "407"
branch_labels = None
depends_on = None

VERSION = "v4.85-waiting"
_REP = "Waiting for room now only means room. Under your list, one line says how many people are waiting, what your inboxes send a day, how much of that follow-ups already take and about how many days the line takes to clear, with a link to the inbox settings. People who aren't waiting for room are listed separately with their own reason: Not a fit, an account on hold, a campaign that isn't live, or a start date."
_ADMIN = _REP + " To change what a rep's inboxes send, open the inbox settings from that line: the cap and the warm-up date are there."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-waiting-for-room": ["ae", "sdr", "partner"], "admin-waiting-for-room": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Waiting for room only means room', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
