"""What's new: the Event tasks switch (16 Nov).

Revision ID: 620
Revises: 619
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "620"
down_revision = "619"
branch_labels = None
depends_on = None

VERSION = "v5.55-evtasksw"
_NOTE = "Settings > Events has a new Event tasks switch (admins). It is off. When it is on, an event item that has an owner and a due date gets a task on the owner's My day and Tasks, and the task follows the item's owner and date. Ticking a task never closes the item, and a ticked task is not raised again until the owner or date changes. Nothing is sent outside Beacon."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"events-tasks-switch": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event tasks switch', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
