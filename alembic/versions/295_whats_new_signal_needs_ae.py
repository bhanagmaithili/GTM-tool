"""What's new: a signal at an account with an SDR but no AE stays in Signals > Unmatched for Annie to assign an AE (Rakesh, 5 Nov).

Revision ID: 295
Revises: 293
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is watchtower/triage.py's to_owners and signals.py's intake.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "295"
down_revision = "293"
branch_labels = None
depends_on = None

VERSION = "v4.39-signal-ae"
_REP = (
    "If you're the SDR on an account that has no AE yet, its Sales Navigator signals still reach you as a task in My day, while Annie "
    "picks the AE. Once it has one, signals go to both of you as before."
)
_ANNIE = (
    "Signals > Unmatched now also holds signals at accounts with an SDR but no AE, marked No AE. Assign has the account's SDR already "
    "picked (change it if you like) and the suggested AE filled in; accounts with no owner get both suggested. Only an AE takes a signal "
    "off the list. The SDR still gets the My day task meanwhile, so nothing is missed."
)
_NOTES = {"sdr": _REP, "annie": _ANNIE, "admin": _ANNIE}
_SIMULATIONS = {"annie-signals-assign": ["annie", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Signals wait for an AE', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
