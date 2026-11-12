"""What's new: an unapproved follow-up holds room for 3 days after it's due, then a My day task reminds the rep (12 Nov).

Revision ID: 417
Revises: 418
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "417"
down_revision = "418"
branch_labels = None
depends_on = None

VERSION = "v4.87-room-3d"
_TITLE = "Old unapproved follow-ups stop holding back new people"
_REP = "A follow-up draft you have not approved now holds a place in your day on the day it is due and for the next 3 days. After that it stops holding back new people, so old drafts no longer keep your campaigns from starting. Nothing is skipped or ended: the draft stays in Overdue on Review & send and still goes out when you approve it, ahead of first emails. When you have drafts like this, one task in My day says how many and opens the Overdue section; it closes by itself once they are dealt with. The Waiting for room line also says how many overdue follow-ups no longer hold room."
_ADMIN = _REP + " When you look at a rep on Review & send, the same line shows that rep's number. Follow-ups already approved and on their way keep their place as before."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-followup-room": ["ae", "sdr", "partner"], "admin-followup-room": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": _TITLE, "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
