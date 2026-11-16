"""What's new: a posted piece shows what it has earned (the Measure step).

Revision ID: 731
Revises: 730
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "731"
down_revision = "730"
branch_labels = None
depends_on = None

VERSION = "v5.49-mktmeasuretask"
_NOTES = {
    "marketing": "A week or two after a piece is posted (7 days for posts and newsletters, 14 for articles and pages) you get a Measure task for it, with the numbers so far and \"No data yet\" where none were uploaded. You can add a Measure step to a sequence to set its own days. It only makes the task; nothing is posted or sent, and it runs only while the daily runner is on.",
}
_SIMULATIONS = {"marketing-measure-task": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Measure step', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
