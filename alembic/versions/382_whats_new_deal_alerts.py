"""What's new: deal alerts in the AE daily briefing (10 Nov).

Revision ID: 382
Revises: 381
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "382"
down_revision = "381"
branch_labels = None
depends_on = None

VERSION = "v4.82-dealalerts"
_NOTE = "New: deal alerts in the AE daily briefing chat. Each morning it names the deals that need you: a client waiting on an answer first, stalled deals on Tuesday and Friday, and new events (a stage move, a close date moved, a first meeting booked) once. Each line says what happened, what to do and tags the one person it is for. Mondays add the Reprospect and MQL clean-up. John is told only about what is past its limit, and about deals with no Sales owner."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-deal-alerts": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Deal alerts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
