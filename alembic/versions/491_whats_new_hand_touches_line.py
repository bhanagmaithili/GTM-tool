"""What's new: My Day says how many WhatsApp, iMessage and Video pitch touches wait on Review & send (14 Nov).

Revision ID: 491
Revises: 490
Create Date: 2026-11-14

A What's new row only. The number is a placeholder: Build renumbers on landing.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "491"
down_revision = "490"
branch_labels = None
depends_on = None

VERSION = "v5.20-handline"
_REP = (
    "WhatsApp, iMessage and Video pitch steps in a campaign you review are now cards on Review & send, not tasks on My Day. "
    "My Day shows one line under the header, such as 3 touches waiting on Review & send, that opens it. The line isn't there when none are waiting."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-hand-touches-line": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "My Day: touches waiting on Review & send", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
