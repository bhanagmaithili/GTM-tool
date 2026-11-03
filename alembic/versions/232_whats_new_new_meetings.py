"""What's new for the New meetings number in Analytics.

Revision ID: 232
Revises: 231
Create Date: 2026-11-02

One release row, so people are told at their next login. Nothing else changes.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "232"
down_revision = "231"
branch_labels = None
depends_on = None

VERSION = "v4.3-new-meet"
_NOTES = {
    "ae": "Analytics and your own numbers now show New meetings: accounts reaching Demo scheduled for the first time in the period. Meetings still counts every meeting, repeats included.",
    "admin": "The AE table now shows New meetings beside Meetings, so you can see first meetings apart from repeats.",
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'New meetings in Analytics', CAST(:notes AS jsonb), CAST('[]' AS jsonb), CAST('{}' AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
