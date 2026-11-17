"""What's new: the page a lead came from (17 Nov 2026).

Revision ID: 765
Revises: 764
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "765"
down_revision = "764"
branch_labels = None
depends_on = None

VERSION = "v5.83-pagefrom"
_NOTES = {
    "admin": "A website lead's card now says which page it came from (host and path, no tracking parameters), when the form sent it.",
}
_SIMULATIONS = {"lead-page-from": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Page the lead came from', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
