"""What's new: the webinar results tile on a webinar event's Results tab (E50-2, 18 Nov).

Revision ID: 837
Revises: 834
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "837"
down_revision = "834"
branch_labels = None
depends_on = None

VERSION = "v5.87-webtile"
_NOTE = "A webinar event's Results tab now has a Webinar results section: how many registered, how many attended, the attendance rate, meetings booked with a company an attendee belongs to, and the cost per attendee in each currency (never converted). The people come from the Zoom sync, so until it has run the section says No source yet. Nothing is sent."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-webinar-tile": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: webinar results', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
