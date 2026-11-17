"""What's new: Pillar pages numbers on the Control panel (Search Console, per page).

Revision ID: 835
Revises: 834
Create Date: 2026-11-17

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "835"
down_revision = "834"
branch_labels = None
depends_on = None

VERSION = "v5.91-pillarnums"
_NOTES = {
    "admin": "Control panel: a results tile can now read one channel's pages (for example the Pillar pages): the non-brand Search Console clicks of those pages for the latest synced week, as of that week's Sunday, with the page-by-page numbers behind it. Until the pages are registered as assets and the Google sync has run, the tile says why it has no number instead of showing zero. Marking a page as posted now attaches it to the page already registered at that address instead of making a second one.",
}
_SIMULATIONS = {"admin-pillar-page-numbers": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Pillar page numbers', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
