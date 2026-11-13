"""What's new: Add to sequence on Accounts, and a filter for accounts with people not in a campaign (13 Nov).

Revision ID: 460
Revises: 459
Create Date: 2026-11-13

No schema change: a What's new row only. 459 is a placeholder; Build renumbers in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "460"
down_revision = "459"
branch_labels = None
depends_on = None

VERSION = "v5.02-add-to-seq"
_REP = "On Accounts, pick accounts and use Add to sequence to put their people into a campaign, with the same checks and reasons as on Prospects. The Outreach filter has a new option, At least 1 person not in a campaign, finds the accounts that still have someone to add. Pause campaigns now only shows when something is running in what you picked."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-accounts-add-to-sequence": ["ae", "sdr", "partner"], "admin-accounts-add-to-sequence": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Add accounts people to a sequence from Accounts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
