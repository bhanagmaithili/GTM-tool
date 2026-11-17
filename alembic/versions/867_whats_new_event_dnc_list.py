"""What's new: Events: do-not-contact list (18 Nov).

Revision ID: 867
Revises: 866
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "867"
down_revision = "866"
branch_labels = None
depends_on = None

VERSION = "v5.84-evdnc"
_NOTE = 'A do-not-contact list uploaded with an event import is now kept with the event. When you start a sequence from the event, people on it, or at a company on it, are left out and the reason is shown. Nothing is sent.'
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-dnc-list": ["marketing", "admin"]}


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
            "title": 'Events: do-not-contact list',
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
