"""What's new: a LinkedIn message waits for the connection request when you send by hand too (14 Nov).

Revision ID: 469
Revises: 468
Create Date: 2026-11-14

Rakesh, 14 Nov (R1): a LinkedIn message step waits for the connection request; only that step waits, never the whole sequence; in both the
Watchtower case and the by-hand case. This closes the by-hand gaps left after 7b4fc3b3. No schema change and no row rewritten: a What's new row only.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "469"
down_revision = "468"
branch_labels = None
depends_on = None

VERSION = "v5.13-li-wait"
_REP = (
    "If you do LinkedIn by hand, a campaign's LinkedIn message now waits for its connection request. While the request is still to be sent, or sent and "
    "not accepted, the message shows Waiting for acceptance and has no date; the emails and other steps carry on. Tick the connection task done and the "
    "CRM records the request as sent. When they accept, set their LinkedIn status to Accepted (or Watchtower reads it) and the message comes back as a "
    "task with its note written; any later messages follow one by one. A message whose request is not accepted after 30 days is dropped with the note "
    "Not accepted after 30 days. An acceptance that arrives while someone is paused brings the message back when they resume."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-linkedin-wait-by-hand": ["ae", "sdr", "partner"], "admin-linkedin-wait-by-hand": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "A LinkedIn message waits for the request when you send by hand", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
