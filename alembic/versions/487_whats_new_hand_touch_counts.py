"""What's new: WhatsApp, iMessage, video pitch and voicemails left, in Analytics and the Team activity report (14 Nov).

Revision ID: 487
Revises: 486
Create Date: 2026-11-14

Rakesh, 14 Nov (R15, part two): the by-hand touches are shown in the Analytics activity view, with no targets. No schema change and no row
rewritten: a What's new row only. The call outcome's default label becomes "Left a voicemail" in code; a workspace that saved its own call
outcomes keeps its saved label until an admin renames it in Settings.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "487"
down_revision = "486"
branch_labels = None
depends_on = None

VERSION = "v5.19-hand-count"
_NOTE = (
    "The Analytics activity view has four new columns for each person: WhatsApp, iMessage and Video pitch (touches you logged or marked sent yourself) "
    "and Voicemails left (calls you logged with the outcome Left a voicemail, which are also in Calls). They are by hand: nothing checks them, they have "
    "no target, and they are never added into calls, emails or LinkedIn. The Team activity report has iMessage and Video pitch beside WhatsApp. After a "
    "call, the outcome Voicemail now reads Left a voicemail; put what you said in the call's notes."
)
_ADMIN = _NOTE + " If your workspace saved its own list of call outcomes, rename Voicemail to Left a voicemail in Settings > Fields: a saved list keeps its own labels."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _ADMIN}
_SIMULATIONS = {"rep-hand-touch-counts": ["ae", "sdr", "partner"], "admin-hand-touch-counts": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'By-hand touches and voicemails left, counted on their own', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
