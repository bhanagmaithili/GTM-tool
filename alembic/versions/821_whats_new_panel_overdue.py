"""What's new: the Control panel's Overdue now counts every open past-due task, the same as My day (X-11).

Revision ID: 821
Revises: 820
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "821"
down_revision = "820"
branch_labels = None
depends_on = None

VERSION = "v5.97-paneloverd"
_NOTE = "On the Marketing Control panel, Overdue now counts every open task that is past its due date, including one waiting for approval, the same number My day shows: event, measure, audit and lead tasks that sit under no motion are included, and an item from before this week is no longer missed. Changing the period (week or month) no longer changes Overdue; it still scopes the done and due figures. On My day, a past-due task waiting for approval is under Overdue too."
_NOTES = {"admin": _NOTE, "marketing": _NOTE}
_SIMULATIONS = {"admin-panel-overdue": ["admin"], "marketing-head-panel-overdue": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Panel overdue', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
