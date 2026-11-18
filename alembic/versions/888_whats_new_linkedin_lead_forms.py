"""What's new: a LinkedIn (lead forms) card in Settings > Integrations, off (18 Nov).

Revision ID: 888
Revises: 887
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "888"
down_revision = "887"
branch_labels = None
depends_on = None

VERSION = "v5.99-lilead"
_NOTES = {
    "admin": "LinkedIn lead forms: Settings > Integrations has a new LinkedIn (lead forms) card for admins. It is off, and nothing is read until an admin fills in the app details, presses Test connection, turns the card on and turns on Pull LinkedIn lead form leads in Lead routing > Lead automation, and LinkedIn approves Lead Sync access. Once on, it reads the ad account's lead forms once a day (read only) and adds each response as a lead once, the same way as the lead form CSV upload. Nothing is sent.",
}
_SIMULATIONS = {"admin-linkedin-lead-forms": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn forms', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
