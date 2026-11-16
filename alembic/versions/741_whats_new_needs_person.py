"""What's new: an approval step with nobody behind its role shows on Needs a person.

Revision ID: 741
Revises: 740
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder ("renumber by Build"). Stacked on X-6 (f).
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "741"
down_revision = "740"
branch_labels = None
depends_on = None

VERSION = "v5.57-mktneedper"
_NOTES = {
    "marketing": "When a required approval step names a role that nobody holds yet (for example Product), it now shows on Needs a person in the Control panel, once per kind and role, and leaves the list as soon as someone is named. Until then a piece of that kind cannot be sent for approval. Nothing is sent.",
}
_SIMULATIONS = {"marketing-needs-person": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Needs a person', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
