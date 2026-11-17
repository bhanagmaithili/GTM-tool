"""What's new: Marketing My day is one list grouped by time.

Revision ID: 819
Revises: 818
Create Date: 2026-11-17

No schema change: a What's new row only. Number 815, after 814 (tasks source).
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "819"
down_revision = "818"
branch_labels = None
depends_on = None

VERSION = "v5.91-mkt-myday"
_NOTES = {
    "admin": "My day is now one list of everything on you, grouped only by time: Overdue, Today, This week and Later, with items that have no date in a No date group at the bottom. Each row shows what it is (London event with the event name, Review, Lead, Audit finding, Measure or Task), who owns it and when it is due; click a row to open it. Use the chips above the list to show only one kind. The separate Event deliverables due section and the second Overdue list are gone, and an item with no date no longer vanishes: those items are in this list. Nothing is sent or posted.",
    "marketing": "My day is now one list of everything on you, grouped only by time: Overdue, Today, This week and Later, with items that have no date in a No date group at the bottom. Each row shows what it is (London event with the event name, Review, Lead, Audit finding, Measure or Task), who owns it and when it is due; click a row to open it. Use the chips above the list to show only one kind. The separate Event deliverables due section and the second Overdue list are gone, and an item with no date no longer vanishes: those items are in this list. Nothing is sent or posted.",
}
_SIMULATIONS = {"marketing-my-day-list": ["admin", "marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'My day, one list', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
