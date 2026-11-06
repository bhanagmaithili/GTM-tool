"""What's new: partner account status, people and activity, and working the list in bulk (6 Nov).

Revision ID: 343
Revises: 342
Create Date: 2026-11-06

No schema change: a What's new row only. Partnerships batch 2 (A5, A6). The down_revision is the head this branch was built on (batch 1's 342); Deploy re-points it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "346"
down_revision = "345"
branch_labels = None
depends_on = None

VERSION = "v4.57-p-accounts"
_PARTNER = (
    "A partner account now has a status: Active, Not a fit or Do not contact, with the reason kept. Not a fit and Do not contact stop Partnerships' outreach to its people and "
    "take it off your working lists. The account page shows its people and recent activity. On the list, filter by status, and tick accounts to give them an owner or a status in one go."
)
_NOTES = {"partner": _PARTNER, "admin": _PARTNER}
_SIMULATIONS = {"partner-account-status": ["partner"], "partner-accounts-bulk": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner account status and bulk changes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
