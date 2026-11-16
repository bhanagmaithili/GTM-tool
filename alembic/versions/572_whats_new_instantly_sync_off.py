"""What's new: the Instantly campaign sync is switched off (Rakesh, 16 Nov).

Revision ID: 572
Revises: 571
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The job_health row of the retired job is left as it is. The number is a placeholder: Build
re-parents it onto its train (down_revision is main's head when this was written). Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "572"
down_revision = "571"
branch_labels = None
depends_on = None

VERSION = "v5.37-instantly"
_NOTES = {"admin": "Instantly is no longer used, so its campaign sync has been switched off. It was failing on every run. The 'sync-instantly-campaigns' row is gone from Settings, System health; its past run history is kept in the database and nothing was deleted. Everything Instantly wrote earlier (email activity, statuses on prospects and old sequences) stays readable as before. Nothing changes for campaigns sent from the CRM's own outreach inboxes."}
_SIMULATIONS = {"admin-instantly-sync-off": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Instantly sync switched off', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
