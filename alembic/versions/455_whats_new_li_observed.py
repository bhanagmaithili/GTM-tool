"""What's new: no-address badge, hand-sent connects count, never-opened Mark sent settles at 48 hours (13 Nov).

Revision ID: 455
Revises: 454
Create Date: 2026-11-13

No schema change: a What's new row only. 454 is the partner auto-on What's new in train 216.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "455"
down_revision = "454"
branch_labels = None
depends_on = None

VERSION = "v4.99-liobs"
_REP = "Two small fixes in LinkedIn steps. A LinkedIn step for someone with no LinkedIn address now says No LinkedIn address: add it on its row; click their name to open their page and add it. A connection request you sent by hand from someone's profile, with no step open for it in the CRM, now counts once on that day. A Mark sent that you never opened from the CRM now settles on your word after 48 hours instead of waiting a week for Watchtower to see it."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-linkedin-observed": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn steps: no-address badge and hand-sent connects', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 13), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
