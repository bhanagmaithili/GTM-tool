"""What's new: emails already due go out before first emails to new people when an inbox's day is full (12 Nov).

Revision ID: 407
Revises: 406
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "407"
down_revision = "406"
branch_labels = None
depends_on = None

VERSION = "v4.84-due-first"
_REP = "When an inbox's day is full, emails that are already due, like follow-ups, now go out before first emails to new people. A first email lined up for today can move to tomorrow and show Today's limit on this inbox is used up; you can still send it by hand."
_ADMIN = _REP + " No inbox cap or limit changed."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-due-before-new": ["ae", "sdr", "partner"], "admin-due-before-new": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Due emails go before first emails', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
