"""What's new: a posted piece shows what it has earned (the Measure card).

Revision ID: 719
Revises: 718
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "719"
down_revision = "718"
branch_labels = None
depends_on = None

VERSION = "v5.48-mktmeasure"
_NOTES = {
    "marketing": "Open a posted piece in Review and send and you now see a Measure card: the clicks, impressions and other numbers uploaded for its asset since the week it was posted, with the site totals beside them for context. Where nobody has uploaded a number it says \"No data yet\", never zero. It only reads; nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-measure-card": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Measure card', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
