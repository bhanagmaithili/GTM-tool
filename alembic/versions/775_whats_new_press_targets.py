"""What's new: the press target list in Marketing.

Revision ID: 775
Revises: 774
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "775"
down_revision = "774"
branch_labels = None
depends_on = None

VERSION = "v5.51-mktpress"
_NOTES = {
    "marketing": "New in the Marketing menu: Press targets. Keep the analysts, journalists and podcast hosts we pitch: name, outlet, status, owner and last contact (typed by hand, with who typed it). Every change is in its history. Filter, search, export to CSV, or load an existing list from a CSV with a dry run first. Nothing is sent or drafted from here.",
    "admin": "New in the Marketing menu: Press targets, the analyst and press list (name, outlet, status, owner, last contact set by hand, optional link to a Pitch piece). History on every change, filters, search, CSV export and a CSV import that shows a dry run first. Nothing is sent or drafted from here.",
}
_SIMULATIONS = {"marketing-press-targets": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Press targets', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
