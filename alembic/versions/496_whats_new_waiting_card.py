"""What's new: the waiting card has actions, and every start date says why (14 Nov).

Revision ID: 496
Revises: 495
Create Date: 2026-11-14

Rakesh, 14 Nov (W7). A What's new row only. The number is a placeholder: Build renumbers on landing.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "496"
down_revision = "495"
branch_labels = None
depends_on = None

VERSION = "v5.19-waiting"
_REP = (
    "The card on Review & send about people who haven't started is now one line, such as 20 held as Not a fit, and opens when you click it. Each person has End campaign, or Keep waiting, "
    "which hides them until the reason changes. Each group has End all, which asks you first and says how many. Nothing ends a campaign for you. "
    "People who are only waiting for a start date are not on that card any more: they are in Upcoming as Returns on a date, with why. From now on a Nurture start date says that their campaign finished with no reply and you chose Nurture, and when it starts again. "
    "Start dates made before this just say Starts on a date."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-waiting-card": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "People who haven't started: End campaign, Keep waiting, and why each start date", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
