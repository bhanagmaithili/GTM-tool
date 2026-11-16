"""What's new: Campaigns show ad spend against the cap and budget moves can be proposed (16 Nov).

Revision ID: 696
Revises: 695
Create Date: 2026-11-16

No schema change: a What's new row only. Provisional number; Build renumbers it.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "696"
down_revision = "695"
branch_labels = None
depends_on = None

VERSION = "v5.65-budgetmov"
_NOTES = {
    "admin": "Marketing, Calendar, Campaigns now shows ad spend from the LinkedIn and Reddit exports against each campaign's cap (in the campaign's own currency; other currencies are named, never added). Budget moves: propose moving part of one campaign's cap to another with a reason; an admin approves, which changes the two caps. Nothing is spent or enforced.",
    "marketing": "Campaigns show spend against the cap, and you can propose a budget move between two campaigns with a reason. An admin approves it."
}
_SIMULATIONS = {"admin-budget-moves": ["admin"], "marketing-budget-moves": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Spend against cap and budget moves', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
