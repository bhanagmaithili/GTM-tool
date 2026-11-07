"""What's new: admins can see each rep's learned writing style and reset it (6 Nov).

Revision ID: 364
Revises: 363
Create Date: 2026-11-06

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "364"
down_revision = "363"
branch_labels = None
depends_on = None

VERSION = "v4.69-styles"
_ADMIN = "Settings → Writing styles lists every rep the CRM has learned something about, with how many of their rules are waiting for their OK, in use or turned off. Open one to read their rules, or forget everything learned about them. The rules stay the rep's to approve or turn off: you can see them and reset them, not change them."
_NOTES = {"admin": _ADMIN}
_SIMULATIONS = {"admin-writing-styles": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Writing styles', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 6), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
