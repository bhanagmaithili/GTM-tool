"""What's new: the outreach inbox card says what a skipped warm-up means, shows "N of 0" when nothing can go today, and takes the admin's own today as a warm-up date (12 Nov).

Revision ID: 418
Revises: 409
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from the coordinator.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "418"
down_revision = "409"
branch_labels = None
depends_on = None

VERSION = "v4.88-inbox-day"
_REP = (
    "In Settings > My outreach inboxes, an inbox whose warm-up was skipped now says the day it has been sending since, and that its ramp to the daily cap counts from that day. "
    "The Today line always shows sent of what it can send today, so an inbox that can send nothing today (warming up, paused or disconnected) reads 0 of 0 instead of only a count."
)
_ADMIN = _REP + (
    " Changing the warm-up date of a skipped inbox only changes what it sends when the 21 days from the new date end before the day it has been sending since, and the card now says so. "
    "A date about five weeks back or older puts it on its full cap. You can pick your own today as a warm-up date wherever you are; a later day is still refused."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-inbox-today": ["ae", "sdr", "partner"], "admin-inbox-warmup-date": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Outreach inbox card: skipped warm-up and Today", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
