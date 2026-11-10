"""What's new: a three-dot menu for people waiting for room on a campaign (10 Nov).

Revision ID: 385
Revises: 384
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "385"
down_revision = "384"
branch_labels = None
depends_on = None

VERSION = "v4.75-waiting"
_REP = "On a campaign's People tab, someone who is waiting for room now has the same three-dot menu as everyone else in it. Choose Take out of the sequence to remove them from that campaign, then add them to another one. Pause and Resume stay for people already running."
_ADMIN = _REP
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-waiting-menu": ["ae", "sdr"], "admin-waiting-menu": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Move someone waiting for room to another campaign', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
