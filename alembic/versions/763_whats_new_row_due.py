"""What's new: the Events row and due days on the Control panel and Sequences.

Revision ID: 763
Revises: 762
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "763"
down_revision = "762"
branch_labels = None
depends_on = None

VERSION = "v5.51-mktrowdue"
_NOTES = {
    "admin": "On the Control panel the Be there Events channel now shows See Events tab as its state, and a step of a content sequence is now due at the end of its day in the time zone of the person doing it, so a step due Friday no longer shows Saturday. Tasks already made keep their dates. Nothing is posted or sent.",
    "marketing": "On the Control panel the Be there Events channel now shows See Events tab as its state, and a step of a content sequence is now due at the end of its day in the time zone of the person doing it, so a step due Friday no longer shows Saturday. Tasks already made keep their dates. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-events-row-due-day": ["admin", "marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events row and due days', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
