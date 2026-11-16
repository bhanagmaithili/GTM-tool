"""What's new: a sequence can have a second approver, and its approver can be a role.

Revision ID: 695
Revises: 694
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "695"
down_revision = "694"
branch_labels = None
depends_on = None

VERSION = "v5.47-mktseqappr"
_NOTES = {
    "marketing": "A sequence now has \"Approved by\" and an optional \"Then approved by\": the second approval comes after the first. Either can be a person or a role (like the product reviewer), and you can change them on the sequence's page. Changing them on an approved sequence needs approving again. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-sequence-approvers": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approvers', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
