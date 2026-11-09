"""What's new: Waiting on us only for what needs an answer (9 Nov).

Revision ID: 367
Revises: 366
Create Date: 2026-11-09

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "367"
down_revision = "366"
branch_labels = None
depends_on = None

VERSION = "v4.71-waitingus"
_REP = "A deal now says Waiting on us only when the buyer wrote something that needs an answer: a question, something they asked you to send or sign, or a longer message. A short thank-you or a calendar notice (a proposed new time, an accepted invite) no longer puts a deal there."
_ADMIN = _REP + " The Day review page and its morning email use the same rule, so the Waiting on us list is shorter and every deal on it needs a reply."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-waiting-on-us": ["ae", "sdr", "partner"], "admin-waiting-on-us": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Waiting on us', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 9), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
