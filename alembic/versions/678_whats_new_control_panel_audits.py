"""What's new: audits on the Control panel (CP1d, 16 Nov 2026).

Revision ID: 678
Revises: 677
Create Date: 2026-11-16

No data change: a What's new row only. Placeholder number: Build re-parents it onto its train. Idempotent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "678"
down_revision = "677"
branch_labels = None
depends_on = None

VERSION = "v5.61-ctrlaudits"
_NOTES = {
    "admin": (
        "Each motion page on the Control panel has a new Audits section. Run audit checks the motion with its Studio agent (or, for the ABM coverage report, in the CRM), and Run all audits runs every one that can run. "
        "What a run finds is kept once: a new finding becomes an action item for the channel's owner (or the motion lead) and shows in their My day and Tasks; a finding a later run no longer shows is marked Fixed, please check; "
        "a dismissed one stays quiet unless its details change. Audit runs are switched off until you turn them on in the section, because each Studio run costs money. Nothing is sent."
    ),
    "marketing": "A Control panel audit can now hand you an action item: its title starts with the audit's name and it carries the finding's details. Find it in your My day and Tasks like any other item.",
}
_SIMULATIONS = {"marketing-control-panel-audits": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel audits', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
