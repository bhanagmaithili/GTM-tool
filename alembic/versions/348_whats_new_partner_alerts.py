"""What's new: the bell and Inbox follow the workspace, alert rules can be limited to one, and the morning review email covers Partnerships (6 Nov).

Revision ID: 348
Revises: 346
Create Date: 2026-11-06

No schema change: a What's new row only. Partnerships batch 3 (B4, B5, B6, B7). Deploy re-points the down_revision.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "348"
down_revision = "346"
branch_labels = None
depends_on = None

VERSION = "v4.58-p-alerts"
_PARTNER = (
    "The bell and Inbox now show the workspace you are in: Partnerships alerts in Partnerships, Sales alerts in Sales. A line tells you how many are waiting in the other one. "
    "The morning Day review email gains a Partnerships section when partner deals need a push."
)
_ADMIN = _PARTNER + " In Settings > Notifications, an alert rule can be limited to Sales or Partnerships events; left empty it takes both, as before."
_NOTES = {"partner": _PARTNER, "admin": _ADMIN}
_SIMULATIONS = {"partner-inbox-workspace": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Alerts and the morning email by workspace', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
