"""What's new: Send later suggests times inside their working hours and shows both clocks (6 Nov).

Revision ID: 359
Revises: 358
Create Date: 2026-11-06

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "359"
down_revision = "358"
branch_labels = None
depends_on = None

VERSION = "v4.64-slots"
_NOTE = "Send later now suggests a few times inside the prospect's working hours, each shown in their time and yours. It skips days your inboxes are already full and says so. If you type a time of your own you see it on their clock too. Nothing changes about the limits: the time is the earliest it can go."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-send-slots": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Suggested send times', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
