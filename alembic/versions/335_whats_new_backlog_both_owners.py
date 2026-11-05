"""What's new: an Account Backlog account leaves Unassigned only with an AE and an SDR, and the SDR suggested goes by where its prospects are (Annie, 5 Nov).

Revision ID: 335
Revises: 334
Create Date: 2026-11-06

No schema change: a What's new row only. The rules are sourcing/backlog.py and sourcing/owner_suggestions.py.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "335"
down_revision = "334"
branch_labels = None
depends_on = None

VERSION = "v4.44-bothowners"
_NOTE = (
    "In the Account Backlog, an account now leaves Unassigned only when it has both an AE and an SDR, in either order. Until then it stays "
    "listed with who's chosen, and the AE is still written and told as soon as they're picked. The SDR suggested goes by where its "
    "prospects are: Dyuthith when more than half of those with a known country are outside the US, otherwise the other SDRs in turn. "
    "It's only a suggestion; you choose."
)
_NOTES = {"annie": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"annie-backlog-both-owners": ["annie", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'An AE and an SDR for the backlog', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
