"""What's new for the quick feedback fixes (spec 53.3, 53.4, 53.7) and the meeting note on campaign cards.

Revision ID: 262
Revises: 260
Create Date: 2026-11-04

No schema change: a What's new row only. Emails already stored keep the 2,000 characters kept then; new ones are kept whole.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "262"
down_revision = "260"
branch_labels = None
depends_on = None

VERSION = "v4.28-feedback"
_EMAILS = "A deal's Emails tab now shows each email whole, the same as Activity, with the earlier messages it quotes one click away under Show earlier messages."
_MEETING = (
    "In Review & send, a campaign card now notes when someone else at the account has a meeting booked (or missed one this week), "
    "with Pause campaign beside it if you'd rather wait. Nothing pauses by itself."
)
_TRAINING = "Training's Show me now waits for you: each step stays until you press Next, and Back goes back. Switch on Autoplay on the step card to have it run by itself as before."
_NOTES = {
    "sdr": (
        f"{_EMAILS} {_MEETING} My day lists only work on accounts you're the SDR or AE of (and prospects that are yours alone). Once a meeting with an account "
        f"has been held, or its deal is at Demo done or later, its follow-ups and campaign steps leave your My day; a booked meeting, a no-show or "
        f"a cancelled one leaves them there so you can book again. Campaigns themselves don't change. {_TRAINING}"
    ),
    "ae": (
        f"{_EMAILS} {_MEETING} My day lists only work on accounts you're the AE or SDR of. Your deal work stays as it was, and when an account moves to you, "
        f"the open tasks the last owner had on it come with it. {_TRAINING}"
    ),
    "admin": (
        f"{_EMAILS} My day now shows a person only the work on accounts they're the SDR or AE of, and hides SDR prospecting once a meeting with the "
        f"account is held (or its deal is at Demo done or later). When an account's owner changes, its open tasks move to the new owner. "
        f"Partnerships uses its own partner owners. {_TRAINING}"
    ),
}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Whole emails, your own My day, training at your pace', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) "
            "ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
