"""What's new: Counted by on a lead source is a picker (Rakesh, 17 Nov).

Revision ID: 765
Revises: 764
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "765"
down_revision = "764"
branch_labels = None
depends_on = None

VERSION = "v5.82-rulepicker"
_NOTES = {
    "admin": "On a motion's Conversion section, Counted by is now a picker. Choose a lead field from the real list, then its value: lead type offers only its fixed values, other fields take one or several values (any of), and Add a condition needs all of them. A page path such as /case-study/* counts leads by the page they landed on. A wrong field name can no longer be saved. A source that is a record rather than a lead field stays empty.",
    "marketing": "The Counted by picker is on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-rule-picker": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel Counted by picker', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
