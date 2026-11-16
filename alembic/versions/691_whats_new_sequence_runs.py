"""What's new: Marketing sequences, runs in progress and the step editor.

Revision ID: 691
Revises: 670
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "691"
down_revision = "690"
branch_labels = None
depends_on = None

VERSION = "v5.45-mktruns"
_NOTES = {
    "marketing": "Sequences now shows Runs in progress: every period still waiting on a step, late ones first, with \"Step 2 of 4\", who has it and where its draft is. A sequence can have a program and a channel, one step can have its own channel, and an Approve step its own approver. Open a sequence to add, reorder or remove steps. Nothing is posted or sent.",
    "admin": "Sequences and their steps now take a program and channel from the Marketing programs list in Settings, once you have set it up. Until then any channel text is kept as before.",
}
_SIMULATIONS = {"marketing-sequence-runs": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Runs in progress', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
