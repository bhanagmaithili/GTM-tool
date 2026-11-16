"""What's new: who gets reply tasks (16 Nov 2026).

Revision ID: 706
Revises: 705
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "706"
down_revision = "705"
branch_labels = None
depends_on = None

VERSION = "v5.63-replyowner"
_NOTES = {
    "admin": "Newsletter replies has a new row, Who gets reply tasks: pick the person who gets a reply task when neither the account's owner nor the Newsletter channel's owner works in Marketing. It starts empty, and then the task goes to whoever uploaded the replies, with a note in the upload result.",
}
_SIMULATIONS = {"marketing-reply-task-owner": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Reply task owner', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
