"""What's new: event passes show their state in words, label included and sponsored passes, and ask before Decline (Rakesh, 16 Nov).

Revision ID: 579
Revises: 572
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "579"
down_revision = "572"
branch_labels = None
depends_on = None

VERSION = "v5.50-evpasses2"
_MARKETING = "Passes on an event are easier to read and safer to change. Each pass shows its state in plain words, and a state the screen does not know yet is still shown in words, never blank. Each pass says whether it is included in the package or sponsored, and its history shows who did each step with a readable date. Decline now asks you to confirm first, and you can add a note. While one pass is saving, only its own buttons are disabled, and a failed save shows a message. You and the person who nominated a pass can decline it; other people no longer see a Decline button. Nothing is sent."
_REP = "Passes on an event are easier to read and safer to change. Each pass shows its state in plain words, says whether it is included in the package or sponsored, and its history shows who did each step with a readable date. Decline, on a pass you nominated, now asks you to confirm first, and you can add a note. Nothing is sent."
_NOTES = {"marketing": _MARKETING, "ae": _REP, "sdr": _REP, "admin": _MARKETING}
_SIMULATIONS = {"events-passes-states": ["marketing", "ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event passes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
