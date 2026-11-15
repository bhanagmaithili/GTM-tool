"""What's new: every account carries a motion (R24 part A, 15 Nov).

Revision ID: 543
Revises: 542
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "543"
down_revision = "542"
branch_labels = None
depends_on = None

VERSION = "v5.31-acct-mot"
_REP = (
    "Every account now has a Motion: M1 Enterprise, M2 Mid-market & SMB or M4 Support automation. It is filled in from the research result when the account is approved. "
    "On Accounts there is a Motion filter (with Not set), a Motion column you can show from the column chooser, and a sort by motion. The account's page shows its Motion next to the status; "
    "if you are the account's AE you can change it there, and what you set is kept: sourcing never overwrites it."
)
_ADMIN = (
    "Every account now carries a Motion (M1 Enterprise, M2 Mid-market & SMB, M4 Support automation on the Sales side). Approving a researched account, or assigning it from the Account Backlog, copies the "
    "research result's motion onto the account. Admins and the account's AE can change it from the Motion tag in the account header; the change is logged under Change history and is never overwritten by sourcing or a later run "
    "(a note is left on the sourcing result instead). Accounts that were approved before today have no motion until a backfill is run: it is a dry run first, as a sheet with counts and the list of accounts it cannot place, and nothing is written without Rakesh's word. "
    "Accounts and Prospects can be filtered by motion."
)
_PARTNER = (
    "A partner account's motion (M3 SI partners or M5 Partners) is now filled in when the account is assigned, from its partner sourcing result, and a change you make by hand on the account is logged and kept: "
    "sourcing never overwrites it. Prospects in Partnerships has an Account motion filter under More."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "partner": _PARTNER}
_SIMULATIONS = {"rep-account-motion": ["ae", "sdr"], "admin-account-motion": ["admin"], "partner-account-motion": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Account motion', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
