"""What's new: calls with no number, LinkedIn Send manually, Watchtower's send time, My day's counts, Annie's pause review and
Review & send's new buttons, and filters inside a campaign (P0 batch, Rakesh's "Agreed", 4 Nov).

Revision ID: 281
Revises: 280
Create Date: 2026-11-04

No schema change: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "281"
down_revision = "280"
branch_labels = None
depends_on = None

VERSION = "v4.35-p0-calls"
_REP = (
    "Calls with no number: Start calling skips anyone with no phone number and says how many, with Re-enrich to look them up "
    "(one credit each, only when you click). A number found puts them back in your call queue. If none is found, add one by hand. "
    "LinkedIn on Review & send: Send manually copies the message and opens their profile, so you can send it yourself while "
    "Watchtower is paused, then press Mark sent. Cards waiting for Watchtower show when it plans to send each one, flagged when that's "
    "after the person's hours, and Regenerate works on them too. Clear in a connection note empties it. My day: Overdue, Today and To "
    "approve now scroll to your queue and show exactly those. Review & send cards have no Skip or Discard: use Clear in the message box "
    "or Regenerate for the words, Pause campaign or Pause account (this prospect or the whole account, with a reason), or Mark not fit. "
    "A pause stops at once and goes to Annie: approved, it stays paused; sent back, the campaign carries on and you get a bell. Inside a "
    "campaign, People has All or Mine and AE, SDR and rep filters."
)
_ADMIN = (
    "Phone number not found, linked from the top of Prospects, lists everyone a rep's Re-enrich found no number for, with their AE and "
    "SDR and who looked them up. Add a number there and they're back in the call queue. Re-enrich spends a credit a person and only "
    "runs on a rep's click. Reps can also send LinkedIn steps by hand from Review & send while Watchtower is paused. Pauses to review, "
    "next to Marked not a fit by reps in Sales sourcing (and a My day row), lists every Pause a rep pressed, already paused: Approve keeps "
    "it, Send back carries the campaign on and rings the rep. Your own pauses are approved by you. Inside a campaign, People has All or "
    "Mine and AE, SDR and rep filters."
)
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "annie": _ADMIN}
_SIMULATIONS = {
    "rep-linkedin-send-by-hand": ["ae", "sdr"], "rep-calls-no-number": ["ae", "sdr"], "rep-pause-review": ["ae", "sdr"], "admin-phone-not-found": ["admin", "annie"],
    "admin-pauses-to-review": ["admin", "annie"], "rep-campaign-people-filters": ["ae", "sdr", "admin", "annie"],
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Calls with no number, sending LinkedIn yourself, and pause review', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
