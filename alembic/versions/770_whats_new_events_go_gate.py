"""What's new: an event needs a fit summary and the CEO's recorded decision before it is Qualified (17 Nov).

Revision ID: 770
Revises: 736
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "770"
down_revision = "736"
branch_labels = None
depends_on = None

VERSION = "v5.70-evgo"
_NOTE = "An event now needs two things before it moves from Proposed to Qualified: a fit summary and the CEO's recorded decision. The decision is the qualification request on the event: only the CEO answers it, with Go, Go small or Skip, and always gives the reason; everyone else can comment. A Skip, or a request still waiting, does not count, and the move is refused with a message that names what is missing. Events already Qualified or further along are not asked again. Nothing is sent."
_NOTES = {"admin": _NOTE, "marketing": _NOTE}
_SIMULATIONS = {"events-go-gate": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: the fit check gate', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
