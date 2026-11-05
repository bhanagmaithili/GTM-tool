"""What's new: the ⌘K search answers faster and says Searching… until it has (P0, 5 Nov).

Revision ID: 322
Revises: 321
Create Date: 2026-11-05

No schema change: a What's new row only. The rule is app/api/v1/endpoints/global_search.py (_meeting_rows) and CommandPalette.tsx.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "322"
down_revision = "321"
branch_labels = None
depends_on = None

VERSION = "v4.48-search"
_NOTE = "The search at the top left (⌘K) answers in a moment instead of ten seconds, and says Searching… until it has, so Nothing matches only shows when nothing does."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Faster search', CAST(:notes AS jsonb), CAST('[]' AS jsonb), CAST('{}' AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
