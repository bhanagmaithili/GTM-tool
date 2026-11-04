"""What's new: calls with no number, LinkedIn Send manually, Watchtower's send time, and My day's counts (P0 batch, Rakesh's "Agreed", 4 Nov).

Revision ID: 281
Revises: 276
Create Date: 2026-11-04

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "281"
down_revision = "276"
branch_labels = None
depends_on = None

VERSION = "v4.35-p0-calls"
_REP = (
    "Calls with no number: Start calling skips anyone with no phone number and says how many, with Re-enrich to look them up "
    "(one credit each, only when you click). A number found puts them back in your call queue. If none is found, add one by hand. "
    "LinkedIn on Review & send: Send manually copies the message and opens their profile, so you can send it yourself while "
    "Watchtower is paused, then press Mark sent. Cards waiting for Watchtower show when it plans to send each one, flagged when that's "
    "after the person's hours, and Regenerate works on them too. Clear in a connection note empties it. My day: Overdue, Today and To "
    "approve now scroll to your queue and show exactly those."
)
_ADMIN = (
    "Phone number not found, linked from the top of Prospects, lists everyone a rep's Re-enrich found no number for, with their AE and "
    "SDR and who looked them up. Add a number there and they're back in the call queue. Re-enrich spends a credit a person and only "
    "runs on a rep's click. Reps can also send LinkedIn steps by hand from Review & send while Watchtower is paused."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "annie": _ADMIN}
_SIMULATIONS = {"rep-linkedin-send-by-hand": ["ae", "sdr"], "rep-calls-no-number": ["ae", "sdr"], "admin-phone-not-found": ["admin", "annie"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Calls with no number, and sending LinkedIn yourself', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
