"""What's new: the Aircall phone is back inside the CRM, docked at the bottom left (Rakesh, 4 Nov: "same as how it used to be").

Revision ID: 273
Revises: 272
Create Date: 2026-11-04

No schema change: a What's new row only. The dock's call id goes in calling_dials.aircall_call_id, which migration 263 made.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "273"
down_revision = "272"
branch_labels = None
depends_on = None

VERSION = "v4.33-dock"
_REP = (
    "Aircall calls now ring inside the CRM. The Aircall phone is docked at the bottom left: Call · Aircall starts the call there, and it "
    "rings and ends without leaving the page. Sign in to Aircall inside it once and allow the microphone. Until you do, Aircall rings your "
    "Aircall app instead. Your log, Aircall's recording and its summary land on one call entry. US and India numbers still go by Phone."
)
_NOTES = {
    "ae": _REP,
    "sdr": _REP,
    "admin": (
        "The Aircall phone is back inside the CRM, docked at the bottom left. It shows only for reps whose Aircall user and number are "
        "saved in Settings > Calling, while Aircall is on and connected. Any rep marked Not set up or Suggested, not saved there won't see "
        "it, so save their rows (Save all suggested matches, then each number). Each rep signs in to Aircall inside the phone once. The "
        "country rules and the per-call choice are unchanged."
    ),
}
_SIMULATIONS = {"rep-aircall-dock": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'The Aircall phone is back in the CRM', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
