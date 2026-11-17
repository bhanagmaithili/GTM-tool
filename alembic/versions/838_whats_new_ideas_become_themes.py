"""What's new: ideas become themes. A sequence with no theme step takes the channel's next Accepted idea as its theme.

Revision ID: 838
Revises: 837
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "838"
down_revision = "837"
branch_labels = None
depends_on = None

VERSION = "v5.62-ideatheme"
_NOTES = {
    "marketing": "When the daily runner makes a run for a sequence with no theme step, it takes the channel's next Accepted backlog idea as the theme. The idea becomes Scheduled and gets a history line. Ideas waiting for approval are never taken. Nothing is sent or posted.",
    "admin": "Sequences with no theme step now take the channel's next Accepted backlog idea as the run's theme (the idea becomes Scheduled, with a history line). Ideas waiting for approval are never taken. Nothing is sent or posted.",
}
_SIMULATIONS = {"marketing-ideas-become-themes": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ideas to themes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
