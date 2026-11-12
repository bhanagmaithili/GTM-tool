"""What's new: marked-sent LinkedIn steps are confirmed faster (12 Nov).

Revision ID: 416
Revises: 415
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "416"
down_revision = "415"
branch_labels = None
depends_on = None

VERSION = "v4.87-lichecks"
_REP = "A LinkedIn step you marked sent is now confirmed as soon as Watchtower has seen it, within a minute, and one whose step has gone away stops waiting. Watchtower 0.4.1 also confirms it when you are on that person's profile and it shows Pending or Connected."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {'rep-linkedin-checks-faster': ['ae', 'sdr', 'partner', 'admin']}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marked-sent LinkedIn steps are confirmed faster', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
