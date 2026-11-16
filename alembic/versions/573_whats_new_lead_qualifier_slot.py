"""What's new: marketing lead qualification has its own Studio slot (Rakesh, 16 Nov 2026).

Revision ID: 573
Revises: 572
Create Date: 2026-11-16

No schema change and no data change: a What's new row only (admin audience). The number is a placeholder: Build re-parents it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "573"
down_revision = "572"
branch_labels = None
depends_on = None

VERSION = "v5.37-leadqual"
_ADMIN = "Marketing lead qualification now has its own Studio slot, off until an admin sets it up; leads wait for a person until then. It is marketing.qualify in Settings > Agents & Workflows (Studio slots), separate from account research, which is unchanged."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-lead-qualifier-slot": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Lead qualifier', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
