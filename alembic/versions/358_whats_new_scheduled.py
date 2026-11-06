"""What's new: scheduled emails show as Scheduled, and a held one tells you why (6 Nov).

Revision ID: 358
Revises: 357
Create Date: 2026-11-06

No schema change: a What's new row only. Provisional number: Deploy assigns the real one.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "358"
down_revision = "357"
branch_labels = None
depends_on = None

VERSION = "v4.63-sched"
_NOTE = "An email you approved for later now shows a Scheduled badge in Review & send, with when it goes. If it can't go at its time because they replied, opted out, were marked do not contact or not interested, or the campaign stopped, it is held, never sent, and you get a task saying which and why. A deal reply you scheduled is taken back to a draft if they write back before it goes."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-scheduled-state": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Scheduled emails', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
