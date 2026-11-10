"""What's new: a section bar on My day and Review & send, and the queue counts things (10 Nov).

Revision ID: 373
Revises: 372
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "373"
down_revision = "372"
branch_labels = None
depends_on = None

VERSION = "v4.72-sectionbar"
_REP = "My day and Review & send now have a bar at the top that lists the sections you have, with how many things are in each. It stays in view as you scroll, shows where you are, and a click jumps straight to a section. A section with nothing in it isn't listed, so the bar shows only what you have, and on a phone it scrolls sideways. The numbers now count things, the same everywhere: six close dates to fix is 6, even though they show as one row, and the Approve, Decide and Do tabs say the same. They were counting rows before, so some tab numbers are higher than they were. When you have accounts to deal with (a Not a fit account still in a campaign), a To fix chip takes you to them."
_ADMIN = _REP + " For admins the bar also has the team and sourcing."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-section-nav": ["ae", "sdr"], "partner-section-nav": ["partner"], "admin-section-nav": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A bar for the sections of your day', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
