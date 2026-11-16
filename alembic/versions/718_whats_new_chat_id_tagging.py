"""What's new: Google Chat tagging needs a numeric Chat ID (16 Nov 2026).

Revision ID: 718
Revises: 717
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "718"
down_revision = "717"
branch_labels = None
depends_on = None

VERSION = "v5.79-chatid"
_NOTES = {
    "admin": "Settings > Notifications: a person is tagged in Google Chat only with a numeric Chat ID; otherwise named in plain words.",
}
_SIMULATIONS = {"chat-id-tagging": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Chat tagging by ID', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
