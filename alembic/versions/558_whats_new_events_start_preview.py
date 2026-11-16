"""What's new: see who would start, and who is left out and why, before a sequence starts from an event (Events, 16 Nov).

Revision ID: 558
Revises: 557
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "558"
down_revision = "557"
branch_labels = None
depends_on = None

VERSION = "v5.35-evguard"
_NOTE = "Before Start sequence on an event's Accounts tab, you now see who will start and who is left out and why. People the usual checks stop, such as do not contact, stay out. Partnership-only accounts are never started from here. Customers, CEOs and people below Director are listed on their own to check, and you press Confirm before anyone starts. Nothing sends: every step still waits for the rep."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-start-preview": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event start preview', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
