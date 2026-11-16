"""What's new: customer permissions in the Marketing menu (P-18).

Revision ID: 617
Revises: 616
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "617"
down_revision = "616"
branch_labels = None
depends_on = None

VERSION = "v5.42-mktperm"
_NOTES = {
    "marketing": "New under Customers in the Marketing menu: Permissions. Record what a customer has agreed to let us use (a quote, their logo, a case study or a reference), who agreed, until when, and a link to the sign-off. Every change is logged, and a case study can't be approved without its sign-off. Nothing is sent to the customer.",
    "admin": "Marketing now records customer permissions (Customers > Permissions). One rule is yours: a tick box at the top of that page for whether a case study needs a sign-off on file before it can be approved (on by default). No permissions change.",
}
_SIMULATIONS = {"marketing-permissions": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Permissions', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
