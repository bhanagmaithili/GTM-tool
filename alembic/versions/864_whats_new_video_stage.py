"""What's new: a video shows its approval stage (17 Nov).

Revision ID: 864
Revises: 863
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "864"
down_revision = "863"
branch_labels = None
depends_on = None

VERSION = "v5.99-vidstage"
_NOTE = "A video piece now says which approval stage it is in (the script, then the final file) and what you do next. A link on a piece is only opened when it is a web address. Nothing is sent or posted."
_NOTES = {"marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"marketing-video-stage": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Video stages', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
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
