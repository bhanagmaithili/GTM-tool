"""What's new: Watchtower only reads and sends nothing, so the wording says what you do (14 Nov).

Revision ID: 486
Revises: 485
Create Date: 2026-11-14

Rakesh, 14 Nov (W4): Watchtower is read-only. Words that said it sends for you are corrected to: copy the message, send it on LinkedIn, press Mark sent.
A What's new row only: no schema change and no template or other data is rewritten (the pause notices are gone with W5).
The released What's new rows are left as they were.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "486"
down_revision = "485"
branch_labels = None
depends_on = None

VERSION = "v5.14-li-words"
_REP = (
    "Watchtower only reads LinkedIn and never sends for you. Earlier notes and screens that said Watchtower sends your steps were wrong, and the words are now "
    "corrected. For every LinkedIn step: copy the message (Approve and open link or Open link does it), send it on LinkedIn yourself, then press Mark sent. "
    "Watchtower checks from your own screen that it went. The LinkedIn window on a person no longer has a Send through Watchtower button: use Copy and open in "
    "LinkedIn, send it there, and press Mark sent. A step's time now reads Send it on LinkedIn, not Watchtower sends it."
)
_ADMIN = _REP + " In Settings, the LinkedIn sending card now says Watchtower reads and confirms, and sends nothing."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-linkedin-wording-fixed": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Watchtower reads, you send: the wording is corrected", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
