"""What's new: a campaign's People tab says why someone hasn't started, and Waiting for room only means room there too (12 Nov).

Revision ID: 414
Revises: 409
Create Date: 2026-11-12

No schema change: a What's new row only. The number is provisional; Build fixes the chain at merge.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "414"
down_revision = "409"
branch_labels = None
depends_on = None

VERSION = "v4.86-people-why"
_REP = "On a campaign's People tab, Waiting for room now only means room. Someone who hasn't started for another reason reads Not started, with the reason under it: their account is marked Not a fit, the account is on hold, the campaign isn't live, or they start on a date. Take out of the sequence works for them as before."
_ADMIN = _REP + " For an account someone else put on hold, the line says the rep who put it on hold, or an admin, resumes it."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-people-tab-reasons": ["ae", "sdr", "partner"], "admin-people-tab-reasons": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "The People tab says why someone has not started", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
