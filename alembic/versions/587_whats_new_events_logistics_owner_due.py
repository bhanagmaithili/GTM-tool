"""What's new: booth items, travel and shipments have an owner and a due date (Rakesh, 16 Nov).

Revision ID: 587
Revises: 586
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "587"
down_revision = "586"
branch_labels = None
depends_on = None

VERSION = "v5.56-evlogowner"
_NOTE = "Booth items, shipments and travel on an event now have an owner and a due date. On the Booth tab and the Shipments list you pick who gets each item done and by when; on Travel you set a due date for each traveller's arrangements. Due dates read as plain words such as Tomorrow or 3 days ago, and a late one shows in red. With the event tasks switch on, an open item that has an owner and a due date becomes a task for that person, and the task closes when the item is marked Have it, Covered by the package or Delivered, or when all of a traveller's items are done. Completing the task does not change the item. Nothing is sent."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-logistics-owner-due": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Owner and due on logistics', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
