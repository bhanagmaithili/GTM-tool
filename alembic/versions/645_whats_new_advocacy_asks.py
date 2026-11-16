"""What's new: advocacy asks in the Marketing menu (P-10).

Revision ID: 645
Revises: 644
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "645"
down_revision = "644"
branch_labels = None
depends_on = None

VERSION = "v5.43-mktasks"
_NOTES = {
    "marketing": "New under Customers in the Marketing menu: Advocacy asks. Log each ask you make to a customer (a review, a case study, a reference), then record how it ended. A customer can't be asked again inside the cool-down (90 days to start), and the page shows when the next ask is allowed. A weekly table shows asks and outcomes. Nothing is sent.",
    "admin": "Advocacy asks has one rule that is yours: the days between asks to one customer (90 by default, 0 turns it off), a number box at the top of that page. No permissions change.",
}
_SIMULATIONS = {"marketing-advocacy-asks": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Advocacy asks', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
