"""What's new for a deal and its account always having the same AE and SDR (spec 45.5).

Revision ID: 235
Revises: 234
Create Date: 2026-11-03

One release row, so people are told at their next login. The rule works when someone changes an owner, so nothing in the data changes here.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "235"
down_revision = "234"
branch_labels = None
depends_on = None

VERSION = "v4.3-same-owner"
_REPS = (
    "A live deal and its account now have the same AE and SDR. Change the AE or SDR on a live deal and the account takes it too, and so do its other live deals: "
    "when there are some, you're asked first. Change it on the account and its live deals follow. An SDR can't be picked as an AE, and someone who's left shows as Former user."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": _REPS + " In Accounts, No owner, No SDR and Deal, no owner also list accounts whose AE or SDR has left.",
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Deals and accounts match', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
