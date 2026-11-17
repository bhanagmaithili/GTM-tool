"""What's new: an anonymised fact can say what stands in for its customer.

Revision ID: 746
Revises: 745
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "746"
down_revision = "745"
branch_labels = None
depends_on = None

VERSION = "v5.53-mktstandin"
_NOTES = {
    "marketing": "On Approved facts, an anonymised fact can now say what stands in for its customer, for example \"a UK payroll and HR software provider\". That text goes to the agents instead of the name, and the name itself is never sent. Leave it empty and it stays \"a customer\". The CSV import takes an optional Anonymised name column. Nothing is sent.",
}
_SIMULATIONS = {"marketing-facts-anonymised-name": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Anonymised name', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
