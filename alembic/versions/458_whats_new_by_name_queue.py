"""What's new: a LinkedIn message clears its step by a name that matches one person in your queue (13 Nov).

Revision ID: 458
Revises: 457
Create Date: 2026-11-13

No schema change: a What's new row only. 458/457 are placeholders; Build renumbers.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "458"
down_revision = "457"
branch_labels = None
depends_on = None

VERSION = "v5.01-bynameq"
_REP = "A LinkedIn message you sent now clears its step when the person's name in Messaging matches exactly one person in your waiting steps, even without a company; if two people share a name you are asked to confirm."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-by-name-queue": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn messages clear their step by name', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
