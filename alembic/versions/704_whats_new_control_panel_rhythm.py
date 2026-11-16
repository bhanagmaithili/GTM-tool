"""What's new: action items on the Control panel carry a type, a source and a status (Rakesh, 16 Nov).

Revision ID: 704
Revises: 703
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "704"
down_revision = "703"
branch_labels = None
depends_on = None

VERSION = "v5.74-ctrlrhythm"
_NOTES = {
    "admin": "Repeating action items on the Control panel can now repeat every week, every fortnight, twice or three times a week, or every month. While a channel is parked or blocked, finishing one of its recurring items makes no new one, and its open items are flagged for you to keep or cancel. When the channel restarts, each recurring series that was left without an open item gets its next one, and the Review log says how many. Nothing is sent from here.",
    "marketing": "Rhythms and the park rule are on the Control panel, for marketing admins. Your own Tasks are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-rhythm": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel rhythms', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
