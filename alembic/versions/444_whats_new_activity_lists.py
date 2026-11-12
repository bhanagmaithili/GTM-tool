"""What's new: the lines under My numbers tiles open their lists, and activity lists can be searched, filtered and paged (12 Nov).

Revision ID: 444
Revises: 443
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Build (the next free one on the train).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "444"
down_revision = "443"
branch_labels = None
depends_on = None

VERSION = "v4.92-lists"
_REP = "On My numbers, the small lines under the tiles now open their lists too: connected calls under Calls, and positive and negative replies under Responded. The lists of calls, emails and touches have a search (a person's name or company), a channel filter (email, LinkedIn, calls, other) and pages of 200 with Next and Previous, showing for example '200 of 800', so you can find a touch or show that one is missing. The steps under Your accounts open the accounts or deals that passed that step in the period."
_NOTES = {"sdr": _REP, "ae": _REP, "admin": _REP}
_SIMULATIONS = {"rep-activity-lists": ["sdr", "ae", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Search and page your activity lists', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
