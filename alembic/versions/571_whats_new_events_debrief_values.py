"""What's new: debrief and lead fields always show their real value, and screens say when they could not load (Rakesh, 16 Nov).

Revision ID: 571
Revises: 570
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "571"
down_revision = "570"
branch_labels = None
depends_on = None

VERSION = "v5.43-evdebrief"
_NOTE = "In the event debrief and the Leads tab, a lead's rating, outcome and status now always show the value that is really stored. An older or unusual value appears as readable text instead of being shown as Hot or Open by mistake, and only the field you change is saved. When a screen could not be loaded, such as the debrief, the expected guests, the events list or the leads, it now says so and offers Try again, instead of looking empty. If Arrived, Gave the gift or another save does not go through, you now see a message. Nothing is sent and nothing is removed."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-debrief-values": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Debrief values and load errors', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
