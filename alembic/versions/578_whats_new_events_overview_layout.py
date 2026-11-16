"""What's new: the event Overview is one column of folding sections with a jump bar (Rakesh, 16 Nov).

Revision ID: 578
Revises: 577
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "578"
down_revision = "577"
branch_labels = None
depends_on = None

VERSION = "v5.46-evoverview"
_NOTE = "The event page is easier to read, on a phone too. The Overview is now one column of sections: Fit summary, Progress, Approvals, Documents and Checklist. A jump bar at the top takes you to each one, and each can be folded away; the header shows how many it holds. The fit summary reads as plain lines instead of code, long event and file names wrap instead of running off the screen, and the tabs wrap on a narrow screen and stay in the address when you refresh. The Booth capture button now shows only to people who can capture leads. Nothing is sent and nothing is removed."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "marketing": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"events-overview-layout": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event page is easier to read', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
