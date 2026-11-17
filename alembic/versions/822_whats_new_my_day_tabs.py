"""What's new: Marketing My day has tabs (My day, Upcoming, Done, Team) and the Tasks page moved into it.

Revision ID: 822
Revises: 821
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "822"
down_revision = "821"
branch_labels = None
depends_on = None

VERSION = "v5.96-mydaytabs"
_NOTES = {
    "marketing": "My day now has tabs: My day (overdue, today, this week), Upcoming (later) and Done (newest first). Items with no date show in a No date group at the bottom of My day and of Upcoming. The Tasks page is gone from the menu: its links open here, and a link to one task still opens it. Each thing shows once.",
    "admin": "Marketing's My day now has tabs: My day, Upcoming, Done and Team. Team (you and the Head of Marketing only) shows each person's open, overdue, their own tasks awaiting approval and the approvals waiting on them, most overdue first; below it is the list of approvals that have waited more than 2 days (title, who is waiting, since when; click to open the piece or task). Items with no date show in a No date group at the bottom. The separate Marketing Tasks page now opens here.",
}
_SIMULATIONS = {"marketing-my-day-tabs": ["marketing"], "admin-my-day-tabs": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'My day tabs', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
