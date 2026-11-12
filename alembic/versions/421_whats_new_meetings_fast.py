"""What's new: Meetings shows the meetings first and the counts a moment later (12 Nov).

Revision ID: 421
Revises: 420
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "421"
down_revision = "420"
branch_labels = None
depends_on = None

VERSION = "v4.84-meetings"
_REP = "The Meetings page now shows your meetings first. The Upcoming, Needs outcome and Past counts, the next-meeting card and the notices about meetings in the next 24 hours fill in a moment later, so the list is there sooner. Nothing else changes."
_ADMIN = _REP
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-meetings-first": ["ae", "sdr", "partner"], "admin-meetings-first": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Meetings shows the list first', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
