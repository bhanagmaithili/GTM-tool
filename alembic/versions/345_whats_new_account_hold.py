"""What's new: Pause account with no campaign running holds the account for you (6 Nov).

Revision ID: 345
Revises: 344
Create Date: 2026-11-06

No schema change: a What's new row only. The table it relies on is migration 344.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "345"
down_revision = "344"
branch_labels = None
depends_on = None

VERSION = "v4.55-acct-hold"
_REP = (
    "Pause account now works when no campaign is running there: it puts the account on hold for you. Nothing new starts for it, no one is added to a campaign of yours and "
    "no draft is written, until the resume date or until you press Resume under \"Accounts on hold\" on Review & send. Annie reviews it like any pause. If the real reason is "
    "that they aren't a fit, Mark not a fit in the same window is the better action."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-account-hold": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pause account, even with nothing running', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
