"""What's new: ROI calculator answers on the lead (17 Nov 2026).

Revision ID: 742
Revises: 741
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "742"
down_revision = "741"
branch_labels = None
depends_on = None

VERSION = "v5.81-roicalc"
_NOTES = {
    "admin": "A lead that came through the ROI calculator now shows what the person put into the calculator and the result it gave, on the lead card. Marketing leads only.",
}
_SIMULATIONS = {"lead-roi-calculator": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'ROI calculator on the lead', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
