"""What's new: Events is in the Marketing menu (Rakesh, 15 Nov).

Revision ID: 553
Revises: 552
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "553"
down_revision = "552"
branch_labels = None
depends_on = None

VERSION = "v5.34-mktevents"
_NOTES = {
    "marketing": "Events is now in the Marketing menu, under Marketing inbound. It is the same Events page the rest of the team sees, and you can do the same things on it as before. Nothing is sent.",
    "admin": "Events now appears in the Marketing workspace menu. It is the same page as before and no permissions change.",
}
_SIMULATIONS = {"marketing-events-menu": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events in Marketing', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
