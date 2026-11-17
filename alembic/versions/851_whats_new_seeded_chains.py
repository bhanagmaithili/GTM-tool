"""What's new: approval chains for hunt lists and ad copy are filled in, the others wait for a name.

Revision ID: 851
Revises: 850
Create Date: 2026-11-18

No schema change: a What's new row only. Placeholder number: Build renumbers it. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "851"
down_revision = "850"
branch_labels = None
depends_on = None

VERSION = "v5.62-mktchseed"
_NOTES = {
    "marketing": "Approval settings now holds a chain for hunt lists (Avinash, John, Rakesh) and for ad copy (Vaisakh, Avinash, Raghav). Review asks, listings, reference approvals, invites and community answers have a chain with one step nobody holds yet: each shows on Needs a person until an admin names someone. Nothing is sent.",
    "admin": "Approval settings: two chains are filled in and five wait for a person (they show on Needs a person). A kind that already had steps was left as it was. Nothing is sent.",
}
_SIMULATIONS = {"marketing-seeded-chains": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Chains to fill in', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
