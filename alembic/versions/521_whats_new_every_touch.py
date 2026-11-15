"""What's new: Sent counts every kind of touch, and so does People reached (Rakesh, 15 Nov).

Revision ID: 521
Revises: 520
Create Date: 2026-11-15

No schema change: a What's new row only. Number and parent are Build's to set in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "521"
down_revision = "520"
branch_labels = None
depends_on = None

VERSION = "v5.22-touches"
_ADMIN = (
    "Sent counts every kind of touch. On the campaign funnel, in Sales and in Partnerships, that is every email, call made, LinkedIn request and message, WhatsApp, iMessage and video pitch, "
    "and any new kind of touch the day it is added. A to-do step for the rep and a hand-off step to another tool are not touches and are not counted. A voicemail is counted once, as the call. "
    "People reached on the Activity tab and My numbers follows the same rule, so someone reached only on WhatsApp, iMessage or by video pitch now counts. "
    "The Calls, Emails, LinkedIn and Voicemails left columns and the quota touches are unchanged; quota touches still count email, calls and LinkedIn only."
)
_REP = (
    "People reached on My numbers now counts anyone you reached with any kind of touch: a call, an email, LinkedIn, WhatsApp, iMessage or a video pitch. "
    "Your Calls, Emails and LinkedIn numbers and your quota touches are unchanged."
)
_NOTES = {"admin": _ADMIN, "ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"admin-sent-every-touch": ["admin"], "rep-sent-every-touch": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Sent counts every kind of touch', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
