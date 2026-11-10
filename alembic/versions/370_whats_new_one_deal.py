"""What's new: one deal per account (10 Nov).

Revision ID: 370
Revises: 369
Create Date: 2026-11-10

No schema change: a What's new row only. Numbers from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "370"
down_revision = "369"
branch_labels = None
depends_on = None

VERSION = "v4.73-onedeal"
_REP = "There is now one deal per account. When you start a new deal at an account that already has an open one, you are told right away and the default is to add to the existing deal. Choose \"This is a separate deal\" only when it really is a separate thread, such as a pilot, and say what is separate in a few words. A deal at another record with the same domain counts as the same account."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-one-deal": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'One deal per account', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
