"""What's new: a held step leaves My day once its campaign is paused, and Sort it out goes to it (5 Nov).

Revision ID: 319
Revises: 312
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "319"
down_revision = "312"
branch_labels = None
depends_on = None

VERSION = "v4.47-held-gone"
_REP = (
    "A step held back (Not a fit, finance title, deleted account) now leaves My day's Needs you and Up next once you pause its campaign or account, and "
    "comes back if you resume it. \"Sort it out\" now goes to that step's own row, with its Pause campaign and Pause account buttons."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-held-clears": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Held steps clear once paused', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
