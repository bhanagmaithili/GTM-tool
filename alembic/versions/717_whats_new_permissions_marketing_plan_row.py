"""What's new: Settings > Permissions says who can run the marketing plan (Rakesh, 16 Nov).

Revision ID: 717
Revises: 716
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "717"
down_revision = "716"
branch_labels = None
depends_on = None

VERSION = "v5.78-ctrlmatrix"
_NOTES = {
    "admin": "Settings > Permissions: Run the marketing plan is now clearly CEO by role, and everyone else, admins included, only by a personal grant by name. The row no longer shows a switched-on Admin cell; give or remove access in the Control panel access card below it.",
    "marketing": "In the sequence approver choices, the client step now reads The client step. Nothing else changes in your own pages.",
}
_SIMULATIONS = {"settings-permissions-marketing-plan": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Run the marketing plan in Permissions', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
