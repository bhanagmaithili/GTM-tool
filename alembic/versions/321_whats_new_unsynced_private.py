"""What's new v4.47-private: mail and calendar events from a mailbox that isn't synced show only to the people on them (5 Nov).

Revision ID: 321
Revises: 320
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is read-time (gtm.modules.mailboxes.privacy: email_mapped, meeting_mapped,
unsynced_calendar), so what was synced before 352 follows it too. Nothing is deleted.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "321"
down_revision = "320"
branch_labels = None
depends_on = None

VERSION = "v4.47-private"
_NOTE = (
    "Email and calendar meetings from a mailbox that isn't synced (Rakesh's) now show only to the people on them, "
    "even if they were synced before and a prospect's address is on them. Nobody else, including the account's owner, sees them."
)
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE, "annie": _NOTE, "partner": _NOTE}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Private mail stays private', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
