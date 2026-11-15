"""What's new: the workspace tabs read Sales, Partners and Marketing (Rakesh, 16 Nov).

Revision ID: 557
Revises: 556
Create Date: 2026-11-16

No schema change: a What's new row only. The number and down_revision are placeholders until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "557"
down_revision = "556"
branch_labels = None
depends_on = None

VERSION = "v5.36-wstabs"
_NOTES = {
    "partner": "The workspace tabs at the top of the sidebar now say Partners instead of Partnerships, so Sales, Partners and Marketing fit in one row. It is the same workspace, and every other page still says Partnerships.",
    "marketing": "The workspace tabs at the top of the sidebar now read Sales, Partners and Marketing, so all three fit in one row. Nothing else changes.",
    "admin": "The workspace tabs now say Partners (short for Partnerships) so three tabs fit the sidebar. Only the tab text changed.",
}
_SIMULATIONS = {"workspace-tabs-partner": ["partner"], "workspace-tabs-marketing": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Workspace tabs', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
