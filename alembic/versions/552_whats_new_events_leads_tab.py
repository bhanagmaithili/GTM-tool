"""What's new: the Leads tab on an event lists the leads captured at the booth (Rakesh, 15 Nov).

Revision ID: 552
Revises: 551
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "552"
down_revision = "551"
branch_labels = None
depends_on = None

VERSION = "v5.33-evleads"
_REP = "The Leads tab on an event now lists the leads captured at the booth. For each lead you see who it is, the company, whether it was rated hot, warm or cold, its status and its next step, and who captured it. It is read-only: change a rating or a next step in the debrief. Nothing is sent."
_MARKETING = "The Leads tab on an event now lists the leads captured at the booth, with how many were rated hot, warm or cold, each lead's status and next step, and who captured it. Each is a Marketing inbound lead. It is read-only: ratings and next steps are changed in the debrief. Nothing is sent."
_NOTES = {"ae": _REP, "sdr": _REP, "marketing": _MARKETING, "admin": _MARKETING}
_SIMULATIONS = {"events-leads-tab": ["ae", "sdr", "marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event leads tab', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
