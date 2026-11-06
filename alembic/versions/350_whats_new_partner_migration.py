"""What's new: the Partnerships migration template and dry run (6 Nov).

Revision ID: 350
Revises: 349
Create Date: 2026-11-06

No schema change: a What's new row only. Partnerships batch 4 (B1). Provisional number: Deploy re-points it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "350"
down_revision = "349"
branch_labels = None
depends_on = None

VERSION = "v4.60-p-migrate"
_ADMIN = "Settings > Migration has a Partnerships card: download the template for the partner deals that run offline, upload a filled one and read the dry run. It lists what would be created or updated and every row it would refuse. Nothing is created from it yet."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-partnerships-migration": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partnerships migration template and dry run', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
