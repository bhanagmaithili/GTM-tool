"""What's new: a LinkedIn step with no LinkedIn address gets Search web and a place to save it (6 Nov).

Revision ID: 340
Revises: 339
Create Date: 2026-11-06

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "340"
down_revision = "339"
branch_labels = None
depends_on = None

VERSION = "v4.54-li-address"
_REP = (
    "On a LinkedIn step for someone with no LinkedIn address, Search web copies their name, company and title and opens Google. Find their profile, paste its address "
    "into the box on the card and press Save: Open link works from then on. Only the rep who sends the step, or an admin, can save it."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-linkedin-address": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn: add a missing address', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
