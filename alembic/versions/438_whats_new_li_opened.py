"""What's new: an opened LinkedIn step stays in Due today until it is sent (12 Nov).

Revision ID: 438
Revises: 437
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "438"
down_revision = "437"
branch_labels = None
depends_on = None

VERSION = "v4.95-liopened"
_REP = 'A LinkedIn step you opened but have not sent no longer disappears into Approved. When you press Approve and open link or Open link, the step stays in Due today (or Overdue once its day has passed) on Review & send, and its tag reads Opened, not sent yet: finish it on LinkedIn. It leaves that list when Watchtower sees it sent on LinkedIn, when you press Mark sent, or when it is held. Mark sent is different: it moves to the Watchtower section and says Waiting for Watchtower to confirm. Opening a profile is not sending, so the step keeps asking until it is really done.'
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP}
_SIMULATIONS = {"rep-linkedin-opened": ["ae", "sdr", "partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'An opened LinkedIn step stays in Due today until it is sent', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
