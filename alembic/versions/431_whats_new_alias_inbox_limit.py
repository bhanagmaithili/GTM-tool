"""What's new: the aliases of an outreach inbox have their own daily limit (12 Nov).

Revision ID: 431
Revises: 430
Create Date: 2026-11-12

Rakesh, 12 Nov: an outreach inbox's aliases get their own separate daily limit, not the inbox's. They use the existing per-main-mailbox
limit (alias_mailbox_cap); no new setting. No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "431"
down_revision = "430"
branch_labels = None
depends_on = None

VERSION = "v4.93-alias-cap"
_REP = (
    "An outreach inbox with its own Google sign-in keeps its own daily limit when you turn on aliases of it. Its aliases together have a separate "
    "daily limit on top, so aliases add to what you can send in a day. While the inbox is warming up, paused or disconnected, its aliases wait too."
)
_ADMIN = _REP + " The aliases limit is Outreach a day, per main mailbox in Settings, Outreach: the same one aliases of a mailbox from Connections use."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-alias-inbox-limit": ["ae", "sdr", "partner"], "admin-alias-inbox-limit": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Aliases of an outreach inbox have their own daily limit", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
