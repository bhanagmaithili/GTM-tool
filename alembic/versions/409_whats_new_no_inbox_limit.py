"""What's new: no limit on how many outreach inboxes a rep can connect (12 Nov).

Revision ID: 409
Revises: 408
Create Date: 2026-11-12

No schema change: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "409"
down_revision = "408"
branch_labels = None
depends_on = None

VERSION = "v4.86-no-limit"
_REP = "There is no longer a limit on how many outreach inboxes you can connect, a Google login or an alias of your beacon.li mailbox. Only inboxes on the outreach domains an admin has listed can be connected, and each inbox keeps its own daily cap and warm-up."
_ADMIN = _REP + " The outreach domain list is the guard: a domain that isn't listed is still refused, beacon.li is still protected, and an alias still needs to be verified in Gmail."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-no-inbox-limit": ["ae", "sdr", "partner"], "admin-no-inbox-limit": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'No limit on outreach inboxes', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
