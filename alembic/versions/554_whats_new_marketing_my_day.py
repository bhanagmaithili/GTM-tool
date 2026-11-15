"""What's new: Marketing My day and Tasks (Rakesh, 15 Nov).

Revision ID: 554
Revises: 553
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "554"
down_revision = "553"
branch_labels = None
depends_on = None

VERSION = "v5.35-mktmyday"
_NOTES = {
    "marketing": "Marketing now has a My day, at the top of its menu. It shows how many leads handed to Sales are waiting for a first touch and how many are past the 24-hour window, plus your own open tasks. Tasks opens from My day. These are counts to look at: you cannot change Sales' leads, accounts or deals from here, and nothing is sent.",
    "admin": "The Marketing workspace now has My day and Tasks. They show Marketing's own tasks and read-only counts of leads waiting for Sales. No permissions change.",
}
_SIMULATIONS = {"marketing-my-day": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'My day in Marketing', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
