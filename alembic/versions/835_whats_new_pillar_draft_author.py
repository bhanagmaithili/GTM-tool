"""What's new: an agent's page draft can wait with its author first (Pillar pages), behind an admin switch.

Revision ID: 835
Revises: 834
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. The switch is OFF until an admin turns it on, and nothing is sent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "835"
down_revision = "834"
branch_labels = None
depends_on = None

VERSION = "v5.61-mktpillar"
_NOTES = {
    "marketing": "When an admin turns it on, a page the agent drafts waits with you first, as a draft of your own in Review & send. Edit it or type your own over it, then Send for review: only then does it go to the approval steps. Nothing is posted or sent.",
    "admin": "New switch on Sequences: Author reads the agent's page draft first. It is off until you turn it on. Off, an agent's draft goes straight to its approver as before; on, a page draft lands with its author, who sends it for review. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-pillar-draft-to-author": ["marketing"], "admin-pillar-draft-to-author": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Draft to author', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
