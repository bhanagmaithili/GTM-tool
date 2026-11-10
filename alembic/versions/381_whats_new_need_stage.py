"""What's new: Partnerships stages lose "First", and a Sales stage on the partner board is flagged (10 Nov).

Revision ID: 381
Revises: 380
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "381"
down_revision = "380"
branch_labels = None
depends_on = None

VERSION = "v4.81-needstage"
_NOTE = "In Partnerships, the stages \"First meeting scheduled\" and \"First meeting done\" are now \"Meeting scheduled\" and \"Meeting done\". Nothing moves: deals stay where they are. A deal that sits in a Sales stage is no longer a lane of its own on the Partnerships pipeline: it appears under \"Needs a stage\", so you can open it and move it to a partner stage. Partnerships also no longer creates a deal on its own from a Sales meeting."
_NOTES = {"partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"partner-needs-stage": ["partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner pipeline stages', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
