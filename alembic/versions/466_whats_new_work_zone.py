"""What's new: Work time zone on My Day (14 Nov).

Revision ID: 466
Revises: 465
Create Date: 2026-11-14

No schema change: a What's new row only. Number 466 is a placeholder after 465; Build renumbers and re-parents it in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "466"
down_revision = "465"
branch_labels = None
depends_on = None

VERSION = "v5.12-workzone"
_REP = (
    "My Day now has a Work time zone setting: pick PST, CST, EST, IST or another zone. Your nightly batch of written drafts is then prepared just after midnight in that zone, "
    "and your daily sending room turns over at that midnight, wherever you are. Until you pick one, it follows the workspace's zone (US Central), so in India the batch arrives around midday; picking IST moves it to just after your own midnight. Dates and times on the screens still follow your browser."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-work-timezone": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Pick your work time zone", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
