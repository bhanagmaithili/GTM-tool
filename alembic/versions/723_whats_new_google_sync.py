"""What's new: the Google sync screen on the Control panel (switch OFF).

Revision ID: 723
Revises: 722
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""

import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "723"
down_revision = "722"
branch_labels = None
depends_on = None

VERSION = "v5.67-googlesync"
_NOTES = {
    "admin": "The Control panel has a new Google sync tab. Once someone adds the service account to Search Console and GA4 and pastes its key there (it is never shown again), the CRM can read last week's Search Console and GA4 numbers every Tuesday and fill the results tiles and the Assets numbers with no upload. It ships OFF. Test connection and Dry run read from Google and keep nothing; a number someone uploaded or typed is never overwritten. Google is only read, never changed.",
}
_SIMULATIONS = {"admin-google-sync": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Google sync', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {
            "id": uuid.uuid4(),
            "version": VERSION,
            "at": datetime(2026, 11, 16),
            "notes": json.dumps(_NOTES),
            "ids": json.dumps(list(_SIMULATIONS)),
            "personas": json.dumps(_SIMULATIONS),
        },
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
