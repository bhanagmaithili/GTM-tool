"""What's new: a placeholder Video tool card in Settings > Integrations (C29-1), OFF, contacts nothing.

Revision ID: 818
Revises: 817
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "818"
down_revision = "817"
branch_labels = None
depends_on = None

VERSION = "v5.69-video"
_NOTES = {"admin": "Settings > Integrations has a 'Video tool (not chosen yet)' card for the prebuilt demo videos. The tool is not chosen, so it only keeps a write-only key for later: Test connection says no tool is chosen, nothing is contacted, and it is Off. Nothing else changes."}
_SIMULATIONS = {"admin-video-tool-card": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Video tool card', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 17),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
