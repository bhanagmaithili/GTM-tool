"""What's new: build gates G0 to G10 behind the Standard strip (Rakesh, 17 Nov).

Revision ID: 724
Revises: 723
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "724"
down_revision = "723"
branch_labels = None
depends_on = None

VERSION = "v5.84-gates"
_NOTES = {
    "admin": "Tap a channel's Standard strip and, under the 7 points, you now also see the build gates G0 to G10 with how many are met: set up, sources syncing, suggestions, plan, drafts from central facts, review chain, safe-state execution, status back, results against target, learning and assurance. Each says Yes, Not yet or Not built and why. The claims-check point now reads whether the channel's pieces cite approved facts or claims. Read from the CRM; nothing is typed.",
    "marketing": "The build gates are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-gates": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel build gates', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
