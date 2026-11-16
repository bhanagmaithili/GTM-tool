"""What's new: Suggested chains fill in approval steps for every kind, and a stand-in can cover an approver who is away.

Revision ID: 732
Revises: 726
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder ("renumber by Build"). Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "732"
down_revision = "726"
branch_labels = None
depends_on = None

VERSION = "v5.52-mktchains"
_NOTES = {
    "marketing": "Approval settings now has Suggested chains: pick the SEO reviewer and the head of marketing, check what it would do, then fill in the approval steps for every kind that has none. A kind that already has steps is never changed. A stand-in can approve in place of someone who is away, for the kinds you choose; it is off until you switch it on. Nothing is sent.",
}
_SIMULATIONS = {"marketing-approval-chains": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approval chains', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
