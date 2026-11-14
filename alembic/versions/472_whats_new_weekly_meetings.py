"""What's new: this week's qualified meetings against a weekly target on the Quota tab (14 Nov).

Revision ID: 472
Revises: 471
Create Date: 2026-11-14

No schema change: a What's new row only. Number and parent from Build (the next free one on the train).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "472"
down_revision = "471"
branch_labels = None
depends_on = None

VERSION = "v4.96-weekly"
_AE = (
    "The Quota tab now shows this week's qualified first meetings on your accounts against a weekly target: the plan's monthly target over four, rounded up, so 16 a month is 4 a week. "
    "The week runs Monday to Sunday and the figure opens the meetings it counts. The target comes from the Sales plan, so changing the monthly number in Settings changes it too."
)
_SDR = (
    "The Quota tab now shows this week's qualified meetings you sourced against a weekly target: the plan's monthly target over four, rounded up, so 10 a month is 3 a week. "
    "The week runs Monday to Sunday and the figure opens the meetings it counts. The AE delivers the meeting, so it counts once they mark it qualified."
)
_ADMIN = (
    "The Quota tab's team view now shows the week by pod: the AEs' qualified meetings against their weekly targets (the plan's monthly target over four, rounded up), each rep's own line, "
    "and a link to the meetings behind every figure. SDRs are listed on their own line; the pod total is the AEs', since the AE delivers. Each rep also sees their own week at the top of their Quota tab."
)
_NOTES = {"ae": _AE, "sdr": _SDR, "admin": _ADMIN}
_SIMULATIONS = {"ae-weekly-meetings": ["ae"], "sdr-weekly-meetings": ["sdr"], "admin-weekly-meetings": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'A weekly meeting target', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
