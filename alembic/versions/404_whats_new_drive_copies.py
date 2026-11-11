"""What's new: a Drive file too big to attach goes as a copy shared only with the people on the email (12 Nov).

Revision ID: 403
Revises: 402
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "404"
down_revision = "403"
branch_labels = None
depends_on = None

VERSION = "v4.85-drivecopy"
_REP = "A Drive file over what fits in an email now goes as a copy, made in a \"Beacon CRM shared copies\" folder in your Drive and shared view only with the people on that email, with no Google notice and no link anyone can open. If Google won't share with one of them, the original link stays and the draft says so."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-drive-copies-shared": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Big Drive files on a nudge go as a shared copy', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
