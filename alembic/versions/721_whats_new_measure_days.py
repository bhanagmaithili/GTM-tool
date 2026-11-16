"""What's new: a posted piece shows what it has earned (the Measure days).

Revision ID: 721
Revises: 720
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "721"
down_revision = "720"
branch_labels = None
depends_on = None

VERSION = "v5.50-mktmsrdays"
_NOTES = {
    "admin": "On Sequences you can now set how many days after posting each kind of piece gets its Measure task (posts and newsletters 7, articles and pages 14 to start). Put 0 to switch it off for a kind. Tasks already made keep their dates. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-measure-days": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Measure days', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
