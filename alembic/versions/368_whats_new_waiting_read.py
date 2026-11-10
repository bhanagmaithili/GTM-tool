"""What's new: Waiting on us follows what the client wrote (10 Nov).

Revision ID: 368
Revises: 367
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "368"
down_revision = "367"
branch_labels = None
depends_on = None

VERSION = "v4.72-waitread"
_REP = "Waiting on us now follows what the client actually wrote. Each client email is read once for whether it needs an answer or an action from you: a question, something they ask you to send or do. A thank-you, a \"looks good\" or a note with nothing needed no longer puts the deal under Waiting on us, however it arrived, and a short note with a real ask still does."
_ADMIN = _REP + " The Day review page and its morning email use the same reading."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-waiting-read": ["ae", "sdr", "partner"], "admin-waiting-read": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Waiting on us', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
