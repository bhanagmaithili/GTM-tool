"""What's new: meetings that ended with nothing logged stay on My day until you say what happened (12 Nov).

Revision ID: 413
Revises: 409
Create Date: 2026-11-12

No schema change: a What's new row only. Number from CRM Agent; the parent is the branch's base head and Build sets it to
the train's head when it merges.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "413"
down_revision = "409"
branch_labels = None
depends_on = None

VERSION = "v4.85-stale-meetings"
_REP = "A meeting that ended with nothing logged now stays on My day as \"How did it go?\" until you answer, for up to six weeks (before, it disappeared after three days and never counted as held). Answer Held, No-show or Rescheduled from the row: your answer is final, nothing changes without it, and the meeting is never asked about again."
_ADMIN = _REP + " Open someone's day to see which of their meetings are waiting on that answer. Meetings the CRM already marks held from a recording, notes, a stage move or an email are not asked about."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"meetings-still-scheduled": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Meetings with no outcome stay on My day until you answer', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
