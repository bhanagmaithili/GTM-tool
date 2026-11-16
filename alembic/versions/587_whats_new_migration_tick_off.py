"""What's new: the migration's background job is switched off, as the migration is finished (Rakesh, 16 Nov).

Revision ID: 587
Revises: 586
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. Migration jobs, batches, plans and unmatched rows are left as they are. The number is a
placeholder: Build re-parents it onto its train (down_revision is main's head when this was written). Idempotent: skipped if the version is there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "587"
down_revision = "586"
branch_labels = None
depends_on = None

VERSION = "v5.47-migdone"
_NOTES = {"admin": "The migration is finished, so its background job has been switched off. The 'migration-tick' row is gone from Settings, System health. Settings, Migration still opens and shows every job, batch and the unmatched rows exactly as they were; nothing was deleted. Actions on that screen that waited for the background job (retry, resume, re-plan, a new import, approving older accounts) no longer start anything."}
_SIMULATIONS = {"admin-migration-tick-off": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Migration job switched off', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
