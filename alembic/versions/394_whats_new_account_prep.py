"""What's new: about the account at the top of the call brief (11 Nov).

Revision ID: 394
Revises: 393
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "394"
down_revision = "392"
branch_labels = None
depends_on = None

VERSION = "v4.78-acct-prep"
_REP = "The call brief now opens with About the account: its industry and size, what it does, and the potential angle already written on the account. It reads only what is on the account, so nothing is generated and no credits are used. A part with nothing in it is left out, and if there is nothing at all it says so with a link to the account."
_ADMIN = _REP
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-account-prep": ["ae", "sdr"], "admin-account-prep": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'About the account in the call brief', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 11), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
