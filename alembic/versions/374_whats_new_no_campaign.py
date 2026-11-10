"""What's new: Accounts with no campaign yet on My day (10 Nov).

Revision ID: 370
Revises: 373
Create Date: 2026-11-10

No schema change: a What's new row only. Number and down_revision from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "374"
down_revision = "373"
branch_labels = None
depends_on = None

VERSION = "v4.73-nocampaign"
_REP = "Your My day now has one row, Accounts with no campaign yet, counting the accounts you own (as AE or SDR) where nobody was ever put in a campaign. It leaves out accounts that are Not a fit, on hold or on a live deal. Start campaigns opens your accounts that have prospects but nobody enrolled; Find prospects opens the ones with no prospects yet. In Partnerships the row counts your partner accounts the same way."
_ADMIN = "Your My day now has one row, Accounts with no campaign yet, counting the accounts you own (as AE or SDR) where nobody was ever put in a campaign. It leaves out accounts that are Not a fit, on hold or on a live deal. Start campaigns opens your accounts that have prospects but nobody enrolled; Find prospects opens the ones with no prospects yet. In Partnerships the row counts your partner accounts the same way. On Accounts, the Outreach filter has a new choice, No campaign to start, with the same rule."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-no-campaign": ["ae", "sdr", "partner"], "admin-no-campaign": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Accounts with no campaign yet', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
