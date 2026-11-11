"""What's new: ignored nudges are listed at the end of Review & send, with a reason picked from a short list (12 Nov).

Revision ID: 401
Revises: 398
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "401"
down_revision = "400"
branch_labels = None
depends_on = None

VERSION = "v4.83-ignored"
_REP = "Ignoring a nudge now asks for a reason from a short list (Already handled outside the CRM, Not relevant, Deal is dead, Wrong owner, Other), and the nudges you ignored are listed at the end of Review & send, closed until you open them, with the reason and a Restore button."
_ADMIN = _REP + " Admins see everyone's ignored nudges, can filter by person, and see for each person how many they ignored in the last 7 and 30 days against the nudges made for them. It is only information: nothing acts on it."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-ignored-nudges": ["ae", "sdr", "partner"], "admin-ignored-nudges": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ignored nudges are listed and can be restored', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
