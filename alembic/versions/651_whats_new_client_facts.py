"""What's new: approved facts in the Marketing menu (P-27).

Revision ID: 651
Revises: 650
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "651"
down_revision = "650"
branch_labels = None
depends_on = None

VERSION = "v5.45-mktfacts"
_NOTES = {
    "marketing": "New under Customers in the Marketing menu: Approved facts. Record a number or claim about a customer with where it came from, and someone other than you approves it. Only an approved fact that hasn't expired can go into content, and changing an approved fact sends it back for a new approval. Nothing is sent to the customer.",
    "admin": "Marketing now keeps approved facts per customer (Customers > Approved facts). Admins may approve their own; everyone else needs a second person. Studio runs receive each fact with a confirmed flag. No permissions change.",
}
_SIMULATIONS = {"marketing-approved-facts": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approved facts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
