"""What's new: Sales Navigator signals on accounts only Partnerships works go to the partner AE (5 Nov).

Revision ID: 314
Revises: 313
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "314"
down_revision = "313"
branch_labels = None
depends_on = None

VERSION = "v4.44-p-signals"
_PARTNER = (
    "A Sales Navigator signal on an account only Partnerships works (you're its partner AE, and it has no sales owner) now comes to you as a task "
    "in your Partnerships My day: \"<Person> at <Account> started a new role. Reach out while it's fresh.\" It no longer waits in Signals > Unmatched."
)
_ADMIN = (
    "Signals on accounts only Partnerships works go to the account's partner AE, in Partnerships' My day, and leave Unmatched. "
    "Signals > Sent this week shows the partner AE as the owner. An account with any sales owner is unchanged."
)
_NOTES = {"partner": _PARTNER, "annie": _ADMIN, "admin": _ADMIN}
_SIMULATIONS = {"partner-signals": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner account signals reach the partner AE', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
