"""What's new: Settings > Events says to name the Finance holder as a person (18 Nov).

Revision ID: 859
Revises: 858
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "859"
down_revision = "858"
branch_labels = None
depends_on = None

VERSION = "v5.99-evfinhint"
_NOTE = "Settings > Events, where Finance approvals are set, now says to name the Finance holder as a person and not a role, so a Finance request waits only on them. With no one named, any admin can answer. Nothing changes until an admin names the person."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"events-finance-holder-hint": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Name the Finance holder as a person', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
