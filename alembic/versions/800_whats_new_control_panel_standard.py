"""What's new: the Standard strip on each channel (Rakesh, 17 Nov).

Revision ID: 800
Revises: 799
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "800"
down_revision = "799"
branch_labels = None
depends_on = None

VERSION = "v5.83-standard"
_NOTES = {
    "admin": "Every channel row on the Control panel now has a Standard strip: Rakesh's 7 points (explicit start and channel, central inputs, agents draft, named review chain, tool-API execution with a person making it live, status back automatically, API-synced measurement) with how many the CRM can show are met. Tap the strip to see each point and why. Points the CRM cannot do yet say Not built. It is read from what the CRM already holds; nothing is typed.",
    "marketing": "The Standard strip is on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-standard": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel Standard strip', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
