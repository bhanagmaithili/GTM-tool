"""The What's new note for the Prospects redesign.

Revision ID: 220
Revises: 219
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "220"
down_revision = "219"
branch_labels = None
depends_on = None

VERSION = "v3.7-prospects"
_NOTES = {
    "ae": "Prospects opens on your own people, with your deals and your buyers and champions one click away. A person now opens on where they stand and the one thing to do next.",
    "sdr": "Prospects opens on your own people, least recently touched first, with Never called and Try another channel one click away. A person now opens on where they stand and the one thing to do next.",
    "admin": "Prospects opens on who's waiting for review, and you can approve or reject them right there. Needs data shows the gaps across every account.",
    "annie": "Prospects opens on who's waiting for review, and you can approve or reject them right there. Needs data shows the gaps across every account.",
}
_SIMULATIONS = ["prospects-home", "prospects-review"]
_PERSONAS = {"prospects-home": ["ae", "sdr"], "prospects-review": ["admin", "annie"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The new Prospects page', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(_SIMULATIONS), "personas": json.dumps(_PERSONAS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
