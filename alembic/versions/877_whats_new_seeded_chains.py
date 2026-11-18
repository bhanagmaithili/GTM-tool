"""What's new: the seven approval chains are filled in with their approvers.

Revision ID: 877
Revises: 876
Create Date: 2026-11-18

No schema change: a What's new row only. Placeholder number: Build renumbers it. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "877"
down_revision = "876"
branch_labels = None
depends_on = None

VERSION = "v5.62-mktchseed"
_NOTES = {
    "marketing": "Approval settings now holds all seven chains, in order: hunt lists (Avinash, John, Rakesh), ad copy (Vaisakh, Raghav), review asks and reference approvals (Harika, Harrsha, Raghav), community answers (Harika), listings (Vinay, Raghav) and invites (Abhinav, John, Raghav). A name that could not be matched to one person (Harrsha is matched by his email) shows on Needs a person until an admin names them. Nothing is sent.",
    "admin": "Approval settings: seven chains are filled in. A kind that already had steps was left as it was; a name that matched no one or two people waits on Needs a person. Nothing is sent.",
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
