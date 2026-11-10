"""What's new: a new meeting goes to the right deal (10 Nov).

Revision ID: 371
Revises: 370
Create Date: 2026-11-10

No schema change: a What's new row only. Numbers from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "371"
down_revision = "370"
branch_labels = None
depends_on = None

VERSION = "v4.74-meetdeal"
_REP = "A new meeting at an account with more than one open deal now goes to the deal worked most recently, instead of being left with no deal. If the account really has separate deals (a pilot, a second product), the invite decides: its title or the people invited. If it still is not clear, the account's Sales owner is asked which deal it is for, on the bell."
_ADMIN = _REP + " John is also told once a week of any account that has two open deals and no label saying they are separate, so they can be merged or labelled."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-meeting-deal": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A new meeting goes to the right deal', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
