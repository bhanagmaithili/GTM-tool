"""What's new: the work time zone also moves the inbox send counts and the overdue reminder (14 Nov).

Revision ID: 475
Revises: 474
Create Date: 2026-11-14

No schema change: a What's new row only. Number 468 is a placeholder after 467; Build renumbers and re-parents it in landing order.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "475"
down_revision = "474"
branch_labels = None
depends_on = None

VERSION = "v5.14-workzone2"
_REP = (
    "Your Work time zone on My Day now also moves two more things. The daily send counts on your outreach inboxes (what each has sent today) start again at midnight in your zone, "
    "and the overdue follow-ups reminder is raised, and asked again after you close it, on your own day. Until you pick a zone, both still follow the workspace's zone (US Central)."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-work-timezone-more": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "title": "Work zone moves inbox counts", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
