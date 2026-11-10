"""What's new: exact matching for a pasted list of names on Prospects and Accounts (10 Nov).

Revision ID: 389
Revises: 386
Create Date: 2026-11-10

No schema change: a What's new row only. Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "389"
down_revision = "386"
branch_labels = None
depends_on = None

VERSION = "v4.76-exact-list"
_REP = "Paste several account names into the Prospects or Accounts search and it matches those accounts exactly: the account's name or domain (on Prospects also a person's full name or an email). Capital letters, spaces and endings like Inc or LLC don't matter, and words inside a title no longer bring in other people. Each name shows what it found, and a name no account has is flagged. Untick Match names exactly to get the word search back. A plain search on Accounts now looks at the name, domain and owners, not the industry."
_ADMIN = _REP
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-exact-list": ["ae", "sdr"], "admin-exact-list": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Search a list of accounts exactly', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
