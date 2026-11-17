"""What's new: the Approver column shows the whole approval chain (Rakesh, 17 Nov).

Revision ID: 725
Revises: 724
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "725"
down_revision = "724"
branch_labels = None
depends_on = None

VERSION = "v5.85-chaincol"
_NOTES = {
    "admin": "On the Control panel, a channel's Approver column now shows the full approval chain of the content kind it uses, in order, exactly as Approval settings stores it: for example Harika, then Priya (the product reviewer), then Raghav. A role step shows who holds the role, or says nobody yet, and an optional step says so. Founder posts show the piece's author as the byline person. No step is dropped.",
    "marketing": "The Approver column on the Control panel shows the approval chains from Approval settings, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-chain-column": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel approval chain column', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
