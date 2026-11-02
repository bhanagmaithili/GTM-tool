"""The What's new note for the email check before sending.

Revision ID: 219
Revises: 218
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "219"
down_revision = "218"
branch_labels = None
depends_on = None

VERSION = "v4.1-email-check"
_NOTES = {
    "ae": "Review & send now flags an email only when the address looks wrong, and says why. Validate email checks it in a few seconds, and you decide what to do with the answer.",
    "sdr": "Review & send now flags an email only when the address looks wrong, and says why. Validate email checks it in a few seconds, and you decide what to do with the answer.",
}
_SIMULATIONS = {"rep-email-check": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Check an email before you send', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 2), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
