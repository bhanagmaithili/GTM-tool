"""What's new: A booked partner meeting makes the partner deal (14 Nov).

Revision ID: 519
Revises: 513
Create Date: 2026-11-14

Rakesh, 14 Nov: when a partner account has a meeting booked, its partner deal is made by itself, after checking the account has no open deal in Partnerships. Same one-deal-per-account rule as Sales for the New deal dialog and the import.
A What's new row only: no schema change and no data is rewritten. The placeholder number is renumbered by Deploy on landing.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "519"
down_revision = "513"
branch_labels = None
depends_on = None

VERSION = "v5.22-p-deals"
_REP = (
    "When a meeting is booked with a partner account, its partner deal is now made for you, in Meeting scheduled. The AE and SDR on it are the account's partner AE and SDR, never its Sales owners. "
    "If the account already has an open partner deal, the meeting is added to it and no second deal is made. When the meeting has been held, the deal moves to Meeting done by itself. "
    "A Sales deal on the same company is not in the way: it shows as Also a sales account, with its stage. "
    "In New deal, picking an account that already has an open partner deal now says One deal per account: add to it, with Add to the existing deal and a way to say what makes the new one separate. Nothing happens until the partner deal assistant is switched on."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP + "The automatic deal only runs once the partner deal assistant is ready in Settings. The partner migration dry run now lists partners that already have an open deal, so you can decide before the real import."}
_SIMULATIONS = {"partner-meeting-makes-deal": ["partner"], "partner-one-deal-per-account": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "A booked partner meeting makes the partner deal", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
