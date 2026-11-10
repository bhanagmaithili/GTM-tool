"""What's new: the daily account-meetings post only names real prospects and their own AE (10 Nov).

Revision ID: 380
Revises: 379
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "380"
down_revision = "379"
branch_labels = None
depends_on = None

VERSION = "v4.80-meetpost"
_NOTE = "Tomorrow's Account Meetings in Chat now names only real prospect accounts, and the AE is the account's or deal's own AE. Our legal firm and other vendors, internal meetings and big multi-company events are left out. If an account has no AE, the line says No AE set and John is told."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"admin-account-meetings-post": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Account meetings post', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
