"""What's new: the Backlog list shows each idea's first evidence line with Accept on the row, opens on a named channel, and (behind a switch) an Accept fills a run waiting for its theme.

Revision ID: 841
Revises: 840
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. The fill-a-waiting-run switch is OFF until someone sets it, and nothing is sent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "841"
down_revision = "840"
branch_labels = None
depends_on = None

VERSION = "v5.62-mktqueue"
_NOTES = {
    "marketing": "Backlog now shows each idea's first evidence line on its row, with Accept on the row for the channel's owner, so you can decide without opening it. A link such as /marketing/backlog?channel=Pillar pages opens on that channel. When the switch is turned on, accepting an idea also gives a run that is still waiting for its theme that idea, and closes its Give the theme task. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-pillar-queue": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pillar queue', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
