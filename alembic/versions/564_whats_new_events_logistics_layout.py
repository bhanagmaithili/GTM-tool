"""What's new: the event Logistics tab is one column with a jump bar and collapsible sections (Rakesh, 16 Nov).

Revision ID: 564
Revises: 563
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "564"
down_revision = "563"
branch_labels = None
depends_on = None

VERSION = "v5.42-evlogistic"
_NOTE = "The Logistics tab on an event is now one column, so every list is full width and easy to read. A jump bar at the top takes you to Travel, Booth, Goodies, Shipments, Promotion or On-site tools, and each section can be folded away; the page remembers which you folded. Status dropdowns always show their value in full, for example Done. Nothing is sent and nothing is removed."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-logistics-layout": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event logistics layout', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
