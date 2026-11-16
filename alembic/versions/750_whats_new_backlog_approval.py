"""What's new: the Backlog's idea slot and its optional approval step.

Revision ID: 750
Revises: 749
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "750"
down_revision = "749"
branch_labels = None
depends_on = None

VERSION = "v5.52-mktbklog2"
_NOTES = {
    "marketing": "Backlog can now ask the Marketing agent for ideas: Suggest more (for a channel's owner) once the agent is switched on, and a weekly ask. Its ideas arrive as Suggested for the owner to accept or reject; nothing is accepted for you. Admins can add an approval step so an owner accepting a suggestion sends it to an approver first (off by default). Nothing is sent.",
}
_SIMULATIONS = {"marketing-backlog-ideas": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Backlog ideas', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
