"""What's new: LinkedIn messages and replies from the rep's own screen, and the name match (5 Nov).

Revision ID: 338
Revises: 337
Create Date: 2026-11-05

No schema change: a What's new row only. The down_revision is the head this branch was built on; Deploy re-points it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "338"
down_revision = "337"
branch_labels = None
depends_on = None

VERSION = "v4.49-li-replies"
_REP = (
    "Watchtower 0.3.9 now also reads your LinkedIn conversations with prospects: what you sent and what they replied appear on their timeline. A reply "
    "from the last 30 days stops the sequence and shows you, as an email reply does, unless the person is marked do not contact or you've paused the campaign. "
    "Conversations with anyone who isn't a prospect are never stored. Prospects with no LinkedIn address on file are matched by name and company, and the address is saved."
)
_ADMIN = "Per rep, Settings > Agents & Workflows shows what each LinkedIn read brought in: received, matched and dropped. A reply acts for 30 days."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "annie": _ADMIN}
_SIMULATIONS = {"rep-linkedin-replies": ["ae", "sdr"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'LinkedIn messages and replies', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
