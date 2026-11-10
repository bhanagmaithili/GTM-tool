"""What's new: an account's own SDR or AE isn't held by a teammate's early deal (10 Nov).

Revision ID: 392
Revises: 390
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "392"
down_revision = "390"
branch_labels = None
depends_on = None

VERSION = "v4.77-sdr-deal"
_REP = "If you are the SDR or AE on an account, a teammate's deal there that is still early (such as Reprospect) no longer stops you adding that account's people to a campaign. A deal at demo done or later, or one in the other workspace, still holds them, and anyone not on the account still can't add them."
_ADMIN = _REP
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-sdr-deal": ["ae", "sdr"], "admin-sdr-deal": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Add your account's people despite a teammate's early deal', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
