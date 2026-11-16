"""What's new: who is told about an overdue event deliverable (16 Nov).

Revision ID: 666
Revises: 665
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "666"
down_revision = "665"
branch_labels = None
depends_on = None

VERSION = "v5.62-evesc"
_NOTE = "Settings > Events has a new card, Overdue deliverables: who is told (admins). Pick who hears first and who hears last when an event item stays open past its due date, one list for marketing items and one for sales items, and the days after the due date for each step. Today nobody is named. The alert that does the telling, An event checklist item is overdue, stays OFF, and saving the card never switches it on; it is switched in Settings > Alerts. Nothing is sent by saving."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"events-escalation-settings": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Overdue deliverables: who is told', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
