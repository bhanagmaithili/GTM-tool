"""What's new: an event Start gives an active-deal account's owner a personal-invite task, and refusals show inside the Start dialog (Rakesh, 16 Nov).

Revision ID: 616
Revises: 615
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "616"
down_revision = "615"
branch_labels = None
depends_on = None

VERSION = "v5.57-evinvite"
_NOTE = "Starting a sequence from an event page now treats accounts with an active deal differently. Their people are not put in the sequence. Instead the deal's owner gets a task, \"<event>: personally invite <account>\", to invite them personally. This only happens while event tasks are switched on in Settings, Events. Before you press Confirm, the Start dialog lists those accounts as \"Personal invite task for <owner>\", and a second Start does not make a second task. When the server refuses a Start, the reason now shows inside the Start dialog, not only as a message that disappears. The Booth tab also shows how many meetings are tagged to the event, and a booth meeting shows the event's name on the account's timeline. Nothing is sent, and finishing the task changes nothing on the deal."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-invite-tasks": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Personal invite tasks for event accounts with a deal', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
