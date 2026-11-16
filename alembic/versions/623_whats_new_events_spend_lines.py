"""What's new: spend lines with a currency on every event (Rakesh, 16 Nov).

Revision ID: 623
Revises: 622
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "623"
down_revision = "622"
branch_labels = None
depends_on = None

VERSION = "v5.57-evspend"
_NOTE = "Every event page now has a Spend section: a plain list of what the event costs, one line each with a description, a category, an amount, a currency, a vendor, a date and, if you like, the approval request it belongs to. Use any three-letter currency code (USD, GBP, INR, AED). Each line stays in its own currency and nothing is converted: the section and the Event spend page show one total per currency, never added together. Entered lines are not approved spend; the approved and pending figures still come only from approval requests. Adding, changing and removing a line is recorded in the section's history. Nothing is paid or sent."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-spend-lines": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Spend lines on events', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
