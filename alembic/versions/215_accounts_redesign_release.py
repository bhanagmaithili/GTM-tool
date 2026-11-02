"""The What's new note for the Accounts redesign.

Revision ID: 215
Revises: 214
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "215"
down_revision = "214"
branch_labels = None
depends_on = None

VERSION = "v3.7-accounts"
_NOTES = {
    "ae": "Accounts opens on your own accounts, highest intent first. An account now opens on where it stands and why now, including your open deal's next step.",
    "sdr": "Accounts opens on your own accounts, highest intent first, with Never touched and Thin one click away. An account now opens on where it stands and who you have in each role.",
    "admin": "Accounts opens on what needs fixing: no owner, no SDR, a live deal with no owner, thin accounts and bad domains. An account with an open deal now always shows in the list.",
    "annie": "Accounts opens on what needs fixing: no owner, no SDR, a live deal with no owner, thin accounts and bad domains. Mine lists your own accounts so you can hand them over.",
}
_SIMULATIONS = ["accounts-home", "accounts-review"]
_PERSONAS = {"accounts-home": ["ae", "sdr", "admin", "annie"], "accounts-review": ["admin", "annie"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The new Accounts page', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(_SIMULATIONS), "personas": json.dumps(_PERSONAS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
