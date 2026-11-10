"""What's new: one card for a Not a fit account with a campaign still running (10 Nov).

Revision ID: 369
Revises: 368
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "369"
down_revision = "368"
branch_labels = None
depends_on = None

VERSION = "v4.72-fit-card"
_REP = "A Not a fit account with a campaign still running now has one card, not one for each person and step. It shows on My day and on Review & send under Not a fit, still running, every day until you pause or hold the account, and it goes the moment you do. Press Pause account on the card to stop every campaign there; Annie reviews it like any pause."
_ADMIN = _REP + " Reps no longer get a held card for each person and step at such an account."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-fit-account-card": ["ae", "sdr"], "admin-fit-account-card": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'One card for a Not a fit account', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
