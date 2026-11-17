"""What's new: a comparison page names its competitor before it is sent for review, behind an admin switch.

Revision ID: 867
Revises: 866
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there. The switch is OFF until an admin turns it on, and nothing is sent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "867"
down_revision = "866"
branch_labels = None
depends_on = None

VERSION = "v5.99-compcomp"
_NOTES = {
    "marketing": "A comparison page now has a Competitor box in Review & send. When an admin turns the rule on, you name the competitor before you can Send for review. The agent is told which competitor the page is about. Nothing is posted or sent.",
    "admin": "New switch on Sequences: Comparison pages need a competitor. It is off until you turn it on. Off, a comparison page is sent for review as before; on, its author must name the competitor first. Nothing is posted or sent.",
}
_SIMULATIONS = {"marketing-comparison-competitor": ["marketing"], "admin-comparison-competitor": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Name the rival', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
