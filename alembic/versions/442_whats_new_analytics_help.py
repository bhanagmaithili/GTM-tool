"""What's new: Sales analytics explains each figure, SDR touches drop WhatsApp, waiting meetings are counted as meetings (12 Nov).

Revision ID: 442
Revises: 441
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Build (the next free one on the train).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "442"
down_revision = "441"
branch_labels = None
depends_on = None

VERSION = "v4.90-anhelp"
_SDR = "Sales analytics now explains itself: hover a figure or a step in Your accounts and it says exactly what it counts. Touches no longer include WhatsApp (nothing captures it): they are emails, calls and LinkedIn. First meetings waiting on the AE's call is now a count of meetings, the same number as the list under it, with the points it will be worth once the AE picks the motion. On your own numbers page the Today / 1 week / 1 month choice sits just above the activity cards it changes."
_AE = "Sales analytics now explains itself: hover any card or label and it says what it counts, including Coverage (qualified pipeline as a percent of 3 times the quota). The Today / 1 week / 1 month choice moved from the top of the page to just above the activity cards it changes; the quota and pipeline cards do not change with it."
_NOTES = {"sdr": _SDR, "ae": _AE, "admin": _SDR}
_SIMULATIONS = {"sdr-analytics-help": ["sdr", "admin"], "ae-analytics-help": ["ae"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sales analytics explains each figure', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
