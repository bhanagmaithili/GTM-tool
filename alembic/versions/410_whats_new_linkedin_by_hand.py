"""What's new: LinkedIn steps say you send them yourself and press Mark sent, and Watchtower checks (12 Nov).

Revision ID: 410
Revises: 409
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent/Deploy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "410"
down_revision = "409"
branch_labels = None
depends_on = None

VERSION = "v4.88-linkedin-by-hand"
_REP = (
    "LinkedIn steps no longer say they are waiting for Watchtower to send them, because Watchtower does not send. Review & send now lists them under To send on LinkedIn: "
    "use Open link, send it yourself on LinkedIn, then press Mark sent, and Watchtower checks from your own screen that it went. If your Watchtower has not been seen in 3 days "
    "the step says so: open Chrome with Watchtower so it can check. Send now is gone from LinkedIn steps."
)
_NOTES = {"ae": _REP, "sdr": _REP}
_SIMULATIONS = {"rep-linkedin-sending": ["ae", "sdr"], "rep-linkedin-send-by-hand": ["ae", "sdr"], "rep-send-back": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn steps: send them yourself, Watchtower checks', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
