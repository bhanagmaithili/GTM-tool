"""What's new: the Needs your attention card on Marketing's My day (16 Nov).

Revision ID: 684
Revises: 683
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "684"
down_revision = "683"
branch_labels = None
depends_on = None

VERSION = "v5.61-needsattn"
_NOTES = {
    "marketing": "The marketing head's My day has a Needs your attention card: how many Control panel action items are past their due date or have waited more than two days for approval, with each one listed and linked to its Control panel motion or its task. It only shows what needs a look; nothing is changed or sent from it.",
    "admin": "Marketing's My day shows admins the same Needs your attention card as the marketing head: Control panel action items past their due date and approvals waiting more than two days. Read-only.",
}
_SIMULATIONS = {"marketing-needs-attention": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Needs your attention', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
