"""What's new: a lead converted to a deal starts at Marketing Lead (MQL) (Events, 16 Nov).

Revision ID: 635
Revises: 634
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "635"
down_revision = "634"
branch_labels = None
depends_on = None

VERSION = "v5.61-evconvmql"
_NOTES = {
    "ae": "Convert to deal on an event lead now makes the deal at the Marketing Lead (MQL) stage, counted as a Marketing deal from an event. If the company already has an open deal, that deal is used and its stage is not changed.",
    "sdr": "Convert to deal on an event lead now makes the deal at the Marketing Lead (MQL) stage, counted as a Marketing deal from an event.",
    "marketing": "A converted event lead now starts as a Marketing Lead (MQL) deal, so it counts as Marketing-origin from the event.",
    "admin": "A converted event lead now starts at the Marketing Lead (MQL) stage. If that stage is not in Settings > Deal stages, Convert says so and makes nothing.",
}
_SIMULATIONS = {"events-lead-flow": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Converted event leads start as MQL', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :v"), {"v": VERSION})
