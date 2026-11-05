"""What's new: accounts that come back are re-qualified on today's criteria (Annie and admins; Rakesh, 5 Nov).

Revision ID: 312
Revises: 311
Create Date: 2026-11-05

No schema change: a What's new row only (the table is 311). The rule is gtm/modules/sourcing/returning.py.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "312"
down_revision = "311"
branch_labels = None
depends_on = None

VERSION = "v4.39-requalify"
_ANNIE = (
    "Accounts that come back are now re-qualified on today's criteria before anything is spent on them: an older account, a snooze that ends, an "
    "un-ignore, or a review date that passes. Target goes back to Account Research and gets an intent check, cold and DND included. Needs review "
    "comes to you with the verdict and reason, and gets no intent check until you approve it. Non-target is only recorded: it stays where it was, "
    "with no intent check, and you decide about Not a fit. Prospecting waits for the verdict, and at most 50 accounts a day are checked."
)
_NOTES = {"annie": _ANNIE, "admin": _ANNIE}
_SIMULATIONS = {"annie-requalify-returning": ["annie", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Returning accounts are re-qualified', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
