"""What's new v4.40-history: every rep's Activity history, and admins reading any rep's (P1, 5 Nov).

Revision ID: 304
Revises: 303
Create Date: 2026-11-05

No schema change: a What's new row only. The page is gtm/modules/timeline/rep.py behind /activity-history.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "304"
down_revision = "303"
branch_labels = None
depends_on = None

VERSION = "v4.40-history"
_REP = (
    "Activity history shows everything you've done in one place: emails, calls, LinkedIn, meetings, notes and stage moves, newest "
    "first, each with its account, prospect and deal. Search it (a person's name answers \"did I send them a request?\"), narrow it "
    "to one account or one type, and pick Today, Last 3 days, 1 week or All time. Open it from My day > ••• > Activity history, or "
    "Insights > Activity history."
)
_ADMIN = (
    _REP + " As a leader you can pick any rep, current or former, at the top. Private mail and meetings stay private: you see a rep's "
    "only where it's clearly an account's or you were on it. The whole story of one account, across every rep, is still its Activity tab."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN, "annie": _ADMIN}
_SIMULATIONS = {"rep-history": ["ae", "sdr", "partner"], "admin-rep-history": ["admin", "annie"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Activity history', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
