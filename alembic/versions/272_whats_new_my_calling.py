"""What's new: each rep's own Calling line in Settings, and Aircall email matches that are suggestions until an admin saves them.

Revision ID: 272
Revises: 274
Create Date: 2026-11-04

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "272"
down_revision = "274"
branch_labels = None
depends_on = None

VERSION = "v4.32-my-calling"
_REP = (
    "Settings > Connections now shows your Calling line: the Aircall user and number you call from, or that you're not set up yet. "
    "If it says not set up, ask an admin to save your Aircall user and number in Settings > Calling. Until then, Aircall calls go by Phone."
)
_NOTES = {
    "ae": _REP,
    "sdr": _REP,
    "admin": (
        "In Settings > Calling, an Aircall user found by the rep's email is now marked Suggested, not saved. Aircall only dials for a rep "
        "whose user and number are saved. Save all suggested matches saves every email match at once; then pick each rep's number. "
        "Reps see their own Calling line in Settings > Connections."
    ),
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Your Calling line in Settings', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
