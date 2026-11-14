"""What's new: action items from the weekly review meeting (14 Nov).

Revision ID: 468
Revises: 467
Create Date: 2026-11-14

No schema change: a What's new row only. Number and parent from Build.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "468"
down_revision = "467"
branch_labels = None
depends_on = None

VERSION = "v4.98-actions"
_ADMIN = (
    "New on Sales review: Show review meeting summary. Pick the notes of this week's review call from the last two weeks (or paste them) and the CRM reads the "
    "action items from the notes' Suggested next steps, with who each is for. They are only suggestions, and only you can see them: approve each one (change the "
    "words or the person first if you like) and it becomes a task on that person's My Day and rings their bell. Deny the ones you don't want. Nothing is rewritten by "
    "AI, and the notes themselves are not copied: a pasted note is read and thrown away."
)
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-review-actions": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Action items from the weekly review', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
