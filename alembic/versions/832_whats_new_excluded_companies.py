"""What's new: Excluded companies (17 Nov 2026).

Revision ID: 832
Revises: 831
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "832"
down_revision = "831"
branch_labels = None
depends_on = None

VERSION = "v5.83-excluded"
_NOTES = {
    "admin": "Settings > Sales process has a new card, Excluded companies. List a competitor or a partner-led company there and Sales stops finding, researching, prospecting and emailing it. Deals and history stay. Campaign steps already due wait in Needs you for the rep to end. Partnerships is not affected.",
    "annie": "Excluded companies (a competitor, or a company we only work with as a partner) are skipped by Sales sourcing and prospecting. Campaign steps to their people wait in Needs you; the rep ends the campaign.",
    "sdr": "Campaign steps to people at an excluded company (a competitor or a partner-led company) are not sent. They wait in Needs you: end the campaign.",
}
_SIMULATIONS = {"admin-excluded-companies": ["admin", "annie", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Excluded companies', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
