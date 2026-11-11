"""What's new: a Drive file on a nudge goes in the email as the file itself, so the client can open it (12 Nov).

Revision ID: 402
Revises: 401
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "402"
down_revision = "401"
branch_labels = None
depends_on = None

VERSION = "v4.84-drivefile"
_REP = "A Drive file on a nudge email now goes as the file itself instead of a link to your Drive, and a Google Doc, Sheet or Slides file goes as a PDF, so the client doesn't have to ask for access. Files together stay under 25 MB; what doesn't fit, or what you can't open yourself, stays a link."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-drive-files-attached": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Drive files on a nudge go as real files', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
