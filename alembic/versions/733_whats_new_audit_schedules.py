"""What's new: audit schedules and owners (17 Nov 2026).

Revision ID: 733
Revises: 732
Create Date: 2026-11-17

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "733"
down_revision = "732"
branch_labels = None
depends_on = None

VERSION = "v5.75-audits"
_NOTES = {
    "admin": "Control panel, Audits: each audit can now run by itself (daily, weekly, monthly, before an event or before publishing) and has a Findings go to person. Each new finding becomes one action item for that person, and the item closes by itself when a later run no longer shows the problem. The Community scout has a Watch list and makes a card for each question it finds. New audits are off until you switch each on; nothing is sent.",
}
_SIMULATIONS = {"marketing-audit-schedules": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Audit schedules and owners', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
