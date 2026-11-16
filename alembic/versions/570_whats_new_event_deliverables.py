"""What's new: event deliverables in the checklist, dates that follow the event, tasks only when an admin turns them on (16 Nov).

Revision ID: 570
Revises: 569
Create Date: 2026-11-16

No schema change: a What's new row only. Number and parent are placeholders for Build to renumber on landing.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "570"
down_revision = "569"
branch_labels = None
depends_on = None

VERSION = "v5.39-evtasks"
_NOTE = "An event's checklist now has the deliverables people kept adding by hand: submit the artwork to the organiser's supplier, prepare the booth screen content, confirm the shipping cut-off, send keynote and speaker details, register the passes, and check visas and travel documents. None is required, so no event is held back at Confirmed. Click Add missing items on an existing event to get them. Due dates follow the event: set or change the start date and the due dates that came from the template move with it, while a date you typed stays. Tasks for these items appear in My day only when an admin turns event tasks on, and only for items that have an owner and a due date. Completing a task does not mark the item done; the item on the event page is the one that counts. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-deliverables": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event deliverables', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
