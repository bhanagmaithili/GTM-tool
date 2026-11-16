"""What's new: linking a customer and facts to a content piece.

Revision ID: 661
Revises: 660
Create Date: 2026-11-16

What's new row only (schema in 660). The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "661"
down_revision = "660"
branch_labels = None
depends_on = None

VERSION = "v5.46-mktlinks"
_NOTES = {
    "marketing": "On a content piece you can now say which customer it is about and which approved facts it uses. A case study, or any piece that names a customer, can't be approved until that customer's sign-off is on record, and a fact that isn't approved or has expired blocks approval too. The message says which one to fix. Nothing is sent.",
    "admin": "Content pieces can link a customer and approved facts. Approval (including by link) checks the customer's sign-off under Customers > Permissions and each fact's status. The case-study rule you set in Advocacy rules still applies. No permissions change.",
}
_SIMULATIONS = {"marketing-piece-customer-facts": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Piece customers', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
