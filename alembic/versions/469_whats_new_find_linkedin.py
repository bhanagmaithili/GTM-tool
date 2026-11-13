"""What's new: Find their LinkedIn in Review & send (14 Nov).

Revision ID: 469
Revises: 468
Create Date: 2026-11-14

No schema change: a What's new row only. Number 468 is a placeholder after 467; Build renumbers and re-parents it in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "469"
down_revision = "468"
branch_labels = None
depends_on = None

VERSION = "v5.13-findli"
_REP = (
    "A LinkedIn step for someone with no LinkedIn address now has a Find their LinkedIn button. Press it and the CRM searches the web for their profile, then shows you the name, "
    "company and a link to the page you can open to check it. Press Yes and the address is saved, so Open link works; press No and it won't suggest that page for them again. "
    "It only searches when you press the button, and each rep has 25 finds a day. When nothing sure turns up, or the limit is reached, paste the address as before. Search web is still there."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-find-linkedin": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Find their LinkedIn in Review & send", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
