"""What's new: To and Copy of a nudge email can be chosen on the card (12 Nov).

Revision ID: 452
Revises: 451
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Build (the next free one on the train).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "452"
down_revision = "451"
branch_labels = None
depends_on = None

VERSION = "v4.93-recipients"
_NOTE = (
    "Edit on a nudge email now lets you change who it goes to. To and Copy show as chips you can take off; 'People on this deal' lists the people on the deal, the people on the meeting's invite "
    "and the deal's team to tick, or you can type any address. Someone with no email address or who has asked not to be contacted is shown greyed out with the reason. Someone who has unsubscribed from outreach is marked 'Unsubscribed from outreach' but can still be picked, since this is a one-to-one email about their deal. After a meeting, "
    "'Copy everyone who was in the meeting' adds them all in one click, so the minutes reach everyone. A person who has asked not to be contacted is never sent to, even when only copied."
)
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-email-recipients": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Choose who a nudge goes to', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
