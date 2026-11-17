"""What's new: Events: Meetings booked (18 Nov).

Revision ID: 856
Revises: 855
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "870"
down_revision = "869"
branch_labels = None
depends_on = None

VERSION = "v5.87-evmtgbook"
_NOTE = "On an event's Results tab, the meetings goal and the by-group table now say Meetings booked: meetings held or booked for the event, with cancelled ones left out. The count by group is the same number, now under the name the Control panel uses. Nothing else changes."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-meetings-booked": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 18),
            "title": 'Events: Meetings booked',
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
