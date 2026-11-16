"""What's new: approval chains per kind and the briefing content type (Asks 12, 14, 29).

Revision ID: 681
Revises: 680
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "681"
down_revision = "680"
branch_labels = None
depends_on = None

VERSION = "v5.45-mktchains"
_NOTES = {
    "marketing": "A kind of piece can now have more than one approval step, for example a product check before the final approver. In Review & send the piece shows which step it is on and who it is waiting for. Analyst and PR briefings are a new kind of piece. Kinds with no steps set work as before.",
    "admin": "Review & send > Approval settings now has Approval steps for each kind of piece: add up to five steps, each a person or the owner of the customer account the piece is about. Nothing changes for a kind until you add steps. The step list is copied onto a piece when it is sent for review.",
}
_SIMULATIONS = {"marketing-approval-steps": ["marketing"], "admin-approval-steps": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Approval steps', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
