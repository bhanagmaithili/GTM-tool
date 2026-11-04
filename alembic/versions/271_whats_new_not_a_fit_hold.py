"""What's new: steps to Not a fit accounts and rejected people are held, not sent (reps and admins; Rakesh's "A", 4 Nov).

Revision ID: 271
Revises: 270
Create Date: 2026-11-04

No schema change: a What's new row only. The hold uses the draft's own status and delivery columns (outreach/fit_hold.py).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "271"
down_revision = "270"
branch_labels = None
depends_on = None

VERSION = "v4.31-fit-hold"
_REP = (
    "Steps to people on Not a fit accounts are held, not sent. The same goes for anyone who was rejected. An email or LinkedIn step you "
    "approved for one of them doesn't go: it waits in Needs you on Review & send and My day, saying why. Skip it, or end the campaign. "
    "The CRM never ends the campaign for you, and nothing is deleted. If Not a fit is undone, or the person restored, the step comes back for you to approve again."
)
_NOTES = {
    "ae": _REP,
    "sdr": _REP,
    "admin": (
        "Steps to people on Not a fit accounts are held, not sent. The same goes for rejected people. They're checked at the moment of "
        "sending, in every path (email, Send now and Watchtower's LinkedIn queue), and wait in the rep's Needs you with the reason. Undoing "
        "Not a fit, or Restore on the person, puts them back to the rep to approve again. A campaign someone chose to start past the account being set aside still sends."
    ),
}
_SIMULATIONS = {"rep-not-a-fit-held": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Steps to Not a fit accounts are held', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
