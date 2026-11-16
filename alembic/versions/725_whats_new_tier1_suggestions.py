"""What's new: suggested Tier 1 changes (17 Nov 2026).

Revision ID: 725
Revises: 724
Create Date: 2026-11-17

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "725"
down_revision = "724"
branch_labels = None
depends_on = None

VERSION = "v5.76-tier1prop"
_NOTES = {
    "admin": "Marketing, under the Tier 1 hunt list, has a new Suggested Tier 1 changes card. Press Propose Tier 1 changes and Studio suggests which accounts to keep, replace or add, each with a reason. Nothing changes until someone approves it: who approves is set in Settings, Permissions, Tier 1 approvers (the CEO has it by role); the first forty Tier 1 accounts are approved by an admin who holds it. An approval sets the tier and is kept in the tier log. Nothing is sent.",
    "marketing": "Marketing, under the Tier 1 hunt list, has a new Suggested Tier 1 changes card with suggested keep, replace and add rows and the reason for each. Anyone in Marketing can ask Studio for suggestions; the CEO and whoever is named as a Tier 1 approver in Settings decide each one, and an approval changes the tier and is kept in the tier log. Nothing is sent.",
}
_SIMULATIONS = {"marketing-tier1-suggestions": ["admin", "marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Suggested Tier 1 changes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
