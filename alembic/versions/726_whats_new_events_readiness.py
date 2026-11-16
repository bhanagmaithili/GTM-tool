"""What's new: the event readiness check (17 Nov).

Revision ID: 726
Revises: 725
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "726"
down_revision = "725"
branch_labels = None
depends_on = None

VERSION = "v5.72-evready"
_NOTE = "In the last three weeks before an approved event, the CRM now checks every morning what is still missing: overdue or unowned checklist items, nobody named to travel, travel not arranged, undecided booth items, late shipments, unfinished promotion, untested on-site checks, and no meetings booked. The event's Overview shows the latest report under Readiness. While the Event tasks switch is on, each gap becomes one task for the event's owner, and a gap that is closed closes its task. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-readiness": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: the readiness check', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
