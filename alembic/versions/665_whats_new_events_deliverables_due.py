"""What's new: Event deliverables due in My day and Tasks (Events T4, 16 Nov).

Revision ID: 665
Revises: 664
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind the migrations before it
on its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "665"
down_revision = "664"
branch_labels = None
depends_on = None

VERSION = "v5.61-evdue"
_COMMON = (
    "My day and Tasks now show Event deliverables due: the event tasks assigned to you and the checklist items you own that have a due date, as Overdue, Due today and Next 14 days, grouped by event. "
    "Press an event or a row to open the event. It shows only your own, in your own workspace, and it works even while event tasks are switched off. Nothing is sent and nothing changes by looking at it. "
    "An item with no due date is not listed: give it a due date on the event's checklist."
)
_NOTES = {
    "ae": _COMMON,
    "sdr": _COMMON,
    "marketing": _COMMON + " Marketing My day now shows the list too, where it used to show only counts.",
    "admin": _COMMON + " Finance accounts do not get this list.",
}
_SIMULATIONS = {"events-deliverables-due": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event deliverables due', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
