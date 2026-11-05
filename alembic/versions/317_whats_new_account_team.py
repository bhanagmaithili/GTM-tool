"""What's new: the account's AE and SDR add people past a teammate's outreach, and past a no with a logged reason (5 Nov).

Revision ID: 317
Revises: 310
Create Date: 2026-11-05

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "317"
down_revision = "310"
branch_labels = None
depends_on = None

VERSION = "v4.46-acct-team"
_REP = (
    "Adding people to a sequence: if you're the AE or SDR on an account, \"Contacted by a teammate\" no longer holds its people back (an unanswered call never "
    "counted), unless a deal there is at demo done or later. You can also add someone past a do not contact, an opt-out, not interested, already replied or a "
    "booked meeting. That override exists, it needs a reason, and it's logged with your name on their timeline and in the access log; every email still waits for "
    "a rep's approval. Finance titles, bounced addresses and deleted accounts can't be added by anyone."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-account-team-adds": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Adding people as the account''s AE or SDR', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
