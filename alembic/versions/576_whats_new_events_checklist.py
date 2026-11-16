"""What's new: the event checklist is easier to read, with groups that fold away (Rakesh, 16 Nov).

Revision ID: 576
Revises: 575
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "576"
down_revision = "575"
branch_labels = None
depends_on = None

VERSION = "v5.47-evchklist"
_NOTE = "The checklist on an event is easier to read. Each item is one block with its owner, due date and status together, and nothing is cut off on a phone. The groups (Overdue, Due, Not ready yet, Done) show how many items they hold and fold away; Done starts folded. Dates read as plain dates, History reads in words, and the Add item form has a label on every field. Nothing is sent and nothing is removed."
_NOTES = {"marketing": _NOTE, "ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-checklist-layout": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event checklist layout', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
