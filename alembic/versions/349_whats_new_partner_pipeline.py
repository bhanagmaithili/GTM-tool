"""What's new: filter the partner pipeline by partner type, platforms and tier (6 Nov).

Revision ID: 349
Revises: 348
Create Date: 2026-11-06

No schema change: a What's new row only. Partnerships batch 2b (A8). Provisional number: Deploy re-points it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "349"
down_revision = "348"
branch_labels = None
depends_on = None

VERSION = "v4.59-p-pipeline"
_PARTNER = "The Partnerships pipeline has three new filters: Partner type, Platforms and Tier, from the tags on the partner's account. Pick several and any one matches. Sales' pipeline is unchanged."
_NOTES = {"partner": _PARTNER, "admin": _PARTNER}
_SIMULATIONS = {"partner-pipeline-filters": ["partner"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Partner pipeline filters', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
