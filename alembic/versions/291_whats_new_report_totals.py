"""What's new: report email totals count by the same rule as the dashboard (train 19's privacy rule, CRM Agent, 5 Nov).

Revision ID: 291
Revises: 278
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is gtm/modules/reports/mail.py with gtm.modules.mailboxes.privacy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "291"
down_revision = "278"
branch_labels = None
depends_on = None

VERSION = "v4.38-reports"
_ADMIN = (
    "Report email totals now count by the same rule as the dashboard and its lists: an email counts only when it's clearly an "
    "account's, so every email number agrees. Report totals can drop by the emails that aren't."
)
_NOTES = {"admin": _ADMIN}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Email totals agree everywhere', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
