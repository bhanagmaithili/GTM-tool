"""What's new: meetings count on the accounts and deals a rep owns (14 Nov).

Revision ID: 516
Revises: 515
Create Date: 2026-11-14

No schema change: a What's new row only. Number and parent from Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "516"
down_revision = "515"
branch_labels = None
depends_on = None

VERSION = "v5.22-ownership"
_REP = (
    "Your Meetings number now counts only meetings on deals and accounts you own: the deal's AE, or the account's AE when there is no deal. Being invited to a meeting, "
    "or owning its calendar entry, no longer counts it for you; it counts for the AE who owns it. SDRs keep credit for deals and accounts they sourced. "
    "Every meeting list now says whose it is and why."
)
_ADMIN = (
    "Meetings per rep now follow ownership: the deal's AE, else the account's AE. Calendar owner and invitees no longer decide it. A meeting on a deal and an account "
    "nobody owns counts for no one and shows as Unassigned on the Activity tab, so give that account an AE. Earlier weeks recompute, so a past number can change. "
    "Each meeting list shows the account, the AE and why it is theirs."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-meetings-ownership": ["ae", "sdr"], "admin-meetings-ownership": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Meetings count on what you own', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
