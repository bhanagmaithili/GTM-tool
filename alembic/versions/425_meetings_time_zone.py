"""What's new: Meetings reads times in a time zone you choose, and Brief ready opens the brief (12 Nov).

Revision ID: 425
Revises: 423
Create Date: 2026-11-12

No schema change: a What's new row only (the zone is saved with the person's preferences). Number from CRM Agent; the parent is
the base's head and Build sets it to the train's head when it merges.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "425"
down_revision = "423"
branch_labels = None
depends_on = None

VERSION = "v4.87-mtz"
_ALL = "The Meetings page now has a time zone choice at the top (and in Settings under Connections). The times, the day headings (Today, Tomorrow, dates) and the zone's short name beside each time all follow it, so someone on Pacific time sees a Pacific calendar. Until you choose, it follows your device. It is saved to you, so it is the same on every device, and it changes nothing else in the CRM. On an upcoming meeting, Brief ready is now a link that opens the brief."
_NOTES = {"ae": _ALL, "sdr": _ALL, "partner": _ALL, "admin": _ALL}
_SIMULATIONS = {"meetings-zone": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Meetings in your time zone, and Brief ready opens the brief', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
