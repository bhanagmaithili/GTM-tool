"""What's new: Tasks in the Marketing menu (Rakesh, 16 Nov).

Revision ID: 579
Revises: 578
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "579"
down_revision = "578"
branch_labels = None
depends_on = None

VERSION = "v5.39-mkttasknav"
_NOTES = {
    "marketing": "Tasks now has its own place in the Marketing menu, under My day, and My day and Tasks each light up only on their own page. A link to an event under /marketing/events now opens the Events page instead of showing an empty page.",
    "admin": "The Marketing menu now lists Tasks under My day, and /marketing/events links open the shared Events page. No permissions change.",
}
_SIMULATIONS = {"marketing-tasks-menu": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing menu', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
