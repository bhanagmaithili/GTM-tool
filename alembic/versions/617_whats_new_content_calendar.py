"""What's new: the Content briefs and calendar (M2, item 7; 16 Nov).

Revision ID: 617
Revises: 616
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind the migrations before it
on its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "617"
down_revision = "616"
branch_labels = None
depends_on = None

VERSION = "v5.39-calendar"
_MARKETING = (
    "Marketing has a new Calendar page (Marketing > Calendar) and a Briefs list. A brief says what you mean to make: title, program, channel, goal, audience, due date and owner. "
    "Add one, or make it from a gap you spotted, and it can create a draft asset record that the finished piece will use. The calendar shows briefs and planned assets on their due date and posted assets on the day they went live, "
    "by month or as a week list. One click turns a brief into a Marketing task with the same owner, due date, program and channel. Nothing is sent."
)
_ADMIN = (
    "New table marketing_briefs and the endpoints /marketing/briefs and /marketing/calendar (marketing roles and admins only). A brief may point at a marketing_assets row; the calendar reads briefs by due date and assets by posted date, "
    "and a brief becomes a Marketing-workspace task through POST /marketing/briefs/{id}/task, once per brief. Nothing is sent and nothing existing changes."
)
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"marketing-content-calendar": ["marketing"], "admin-content-calendar": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Content briefs and calendar', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
