"""What's new: a task can be about an event (Rakesh, 16 Nov).

Revision ID: 585
Revises: 579
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "585"
down_revision = "579"
branch_labels = None
depends_on = None

VERSION = "v5.55-evtasksubj"
_NOTE = "A task can now be about an event. In the New task form, About lets you pick an event by name, along with a prospect, deal or account. Every event page has a Tasks section that lists the event's tasks and lets you add one. A task about an event shows the event's name on its card in Tasks and My day, and clicking the name opens the event. A task made this way lands in the workspace of the person it is for. Completing a task does not change the event's checklist. Nothing is sent."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-task-about": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Tasks about events', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
