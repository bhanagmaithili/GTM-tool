"""What's new: the cost per meeting limit setting (17 Nov).

Revision ID: 803
Revises: 802
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "803"
down_revision = "802"
branch_labels = None
depends_on = None

VERSION = "v5.71-evcostlimit"
_NOTE = "Settings > Events has a new card, Cost per meeting limit (admins): the most you will pay for each meeting an event is expected to book. The fit check compares an event's expected cost per meeting with it. Leave it empty and the cost gate says 'not set'. Saving it changes nothing else and sends nothing."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"events-cost-limit": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events: cost per meeting limit', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
