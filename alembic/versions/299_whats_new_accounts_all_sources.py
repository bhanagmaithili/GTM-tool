"""What's new: Accounts lists every account, whatever its source (Rakesh, 5 Nov: "Yes, show them").

Revision ID: 299
Revises: 298
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is accounts/repo.py (origin: none or "all" is every account, "marketing"
or "sales" narrows), and the Source chip on Accounts.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "299"
down_revision = "298"
branch_labels = None
depends_on = None

VERSION = "v4.37-allsources"
_REP = (
    "Accounts now lists every account, marketing-sourced ones too (like Coupa), in All and every tab, in search and in the counts. "
    "A marketing one keeps its Marketing badge. Source narrows the list: Marketing, or Sales for the list as it was."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _REP}
_SIMULATIONS = {"rep-accounts-all-sources": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Accounts lists every account', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
