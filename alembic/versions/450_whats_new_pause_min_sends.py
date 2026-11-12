"""What's new: the sends an inbox needs before bounces can pause it is a setting, default 50 (12 Nov).

Revision ID: 450
Revises: 449
Create Date: 2026-11-12

Rakesh, 12 Nov: "I want to increase it to 50". It was a fixed 20 in code. No schema change and no settings row written: the new default
applies where nobody has set a number. A What's new row only. Number taken as the next after main's head; Build renumbers if taken.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "450"
down_revision = "449"
branch_labels = None
depends_on = None

VERSION = "v5.02-pause-min"
_ADMIN = (
    "Settings, Outreach has a new field: Sends before an inbox can pause. An inbox is paused for bounces only after it has sent this many emails in the last 7 days "
    "and its bounces are over the rate in Pause an inbox at. It was fixed at 20 and now starts at 50; you can set it from 10 to 200. "
    "The mailbox pause in Settings, Sequences uses the same number."
)
_REP = "An outreach inbox is now paused for bounces only after it has sent 50 emails in the last 7 days, not 20. An admin can change the number in Settings, Outreach."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"admin-bounce-pause-min-sends": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Sends before an inbox can pause: now a setting, 50", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
