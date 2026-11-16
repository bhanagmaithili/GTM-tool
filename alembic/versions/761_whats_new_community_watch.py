"""What's new: community watch list and answer check (17 Nov 2026).

Revision ID: 761
Revises: 760
Create Date: 2026-11-17

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "761"
down_revision = "760"
branch_labels = None
depends_on = None

VERSION = "v5.76-watch"
_NOTES = {
    "admin": "Settings, Marketing, Community watch list: the places the community scout reads (a subreddit, forum or group), the topics to look for and who answers there. On Community, an answered card now says Waiting for check until its answer link has been checked live; while the check is off it says Not checked (check is off), never Verified. Both stay off until you switch them on.",
    "marketing": "On Community, an answered card now says Waiting for check, Verified live or Not checked (check is off). The community watch list in Settings is yours to read.",
}
_SIMULATIONS = {"marketing-community-watch": ["admin"], "marketing-answer-check": ["admin", "marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Community watch', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
