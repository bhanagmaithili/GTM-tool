"""What's new: a step held for Not a fit offers only Pause, and Watchtower's send time says its day (rev-346 follow-ups, 4 Nov).

Revision ID: 292
Revises: 287
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "292"
down_revision = "287"
branch_labels = None
depends_on = None

VERSION = "v4.37-held"
_REP = (
    "A step to a Not a fit account or a rejected person now offers only Pause: no Approve, Send manually or Skip, on Review & send "
    "and in My day's What went out. Its note says \"Pause the account, or end the campaign.\" Nothing goes to them, from any button. "
    "Cards waiting for Watchtower now say when it sends with the day: today, tomorrow or the weekday."
)
_ADMIN = "Steps held for Not a fit or a rejected person can't be approved any more, alone or together; reps pause the account or end the campaign. " + _REP.split(". ", 3)[-1]
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "annie": _ADMIN}
_SIMULATIONS = {"rep-not-a-fit-held": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Held steps offer only Pause', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
