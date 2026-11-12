"""What's new: Approve and open link on LinkedIn steps when Watchtower only reads (12 Nov).

Revision ID: 428
Revises: 427
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "428"
down_revision = "427"
branch_labels = None
depends_on = None

VERSION = "v4.90-sendself"
_REP = 'Watchtower reads your LinkedIn screen but does not send, so the button on a LinkedIn step now says Approve and open link. It approves the step and does what Open link does: copies the note or message and opens their conversation, or their profile. Click Connect or send the message there; Watchtower confirms it from your screen, and the card says Waiting for LinkedIn until it does. It never holds the steps after it. Steps you approved earlier keep Open link, Mark sent and Send all back.'
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-linkedin-send-yourself": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approve and open link on LinkedIn steps', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
