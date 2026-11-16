"""What's new: approved facts take any customer, can be anonymised, and can be imported from a CSV.

Revision ID: 726
Revises: 725
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "726"
down_revision = "725"
branch_labels = None
depends_on = None

VERSION = "v5.51-mktfacts3"
_NOTES = {
    "marketing": "Approved facts now take any customer: pick any account, or type the name of one that isn't in the CRM. Mark a fact Anonymised and its customer's name is never printed in a draft or sent to Studio. Add your list in one go with Import a CSV: it checks the file first, creates drafts for someone else to approve, and never changes a fact that already exists. Nothing is sent.",
}
_SIMULATIONS = {"marketing-facts-import": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Facts import', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
