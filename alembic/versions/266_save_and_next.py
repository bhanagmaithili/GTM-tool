"""What's new for Save & Next on Review & send (spec 53.5). No schema change.

Revision ID: 266
Revises: 252
Create Date: 2026-11-04
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "266"
down_revision = "252"
branch_labels = None
depends_on = None

VERSION = "v4.29-save-next"
_REPS = (
    "Review & send now takes you to the next item when you finish one. On the call screen, Save & next (Cmd/Ctrl+Enter) logs the call "
    "and opens the next item, whatever it is: an email opens on its draft, and a call opens ready but dials only when you press Call. "
    "On an email or LinkedIn draft, Approve & next approves exactly as before, so nothing goes that you didn't approve, and Cmd/Ctrl+Enter "
    "works there too. Skip, Mark sent and Acknowledged move on as well, the Deal cycle tab included. If a save fails you stay on the card. "
    "At the end of the list you see what's done and what's left."
)
_NOTES = {"ae": _REPS, "sdr": _REPS}
_SIMULATIONS = {"rep-save-next": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Save & next on Review & send', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
