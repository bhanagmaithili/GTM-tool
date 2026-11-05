"""Takes new accounts: a per-person switch on Settings > Team, and Signals > Unmatched keeps a signal whose AE has left (Rakesh, 5 Nov).

Revision ID: 297
Revises: 294
Create Date: 2026-11-05

users.takes_new_accounts (default on): off means no new-account suggestion picks them (sourcing/owner_suggestions.py,
accounts/suggest.py). What they own stays theirs. Rakesh asked for it off for Yashveer Singh only, matched by his user record: his id,
which Data read from production on 5 Nov (the one user named Yashveer Singh); nothing elsewhere. His role and active status are
unchanged. Plus a What's new row. The downgrade drops the column, and his setting with it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "297"
down_revision = "294"
branch_labels = None
depends_on = None

VERSION = "v4.40-takes-new"
_YASHVEER = "b40b4ed3-4f42-4b3e-bd25-bf14e05beae2"
_ADMIN = (
    "Settings > Team has a New accounts switch for each AE and SDR, on unless you turn it off. Someone with it off is never suggested "
    "for a new account in the Account Backlog, Signals or Older accounts, while what they own stays theirs. Yashveer's is off. "
    "Signals > Unmatched also keeps a signal whose account's AE has left, marked AE has left, with a new AE suggested in Assign; an "
    "SDR who has left is replaced by a suggestion the same way. Not in the CRM now means no account matches it at all."
)
_NOTES = {"annie": _ADMIN, "admin": _ADMIN}


def upgrade() -> None:
    op.add_column("users", sa.Column("takes_new_accounts", sa.Boolean(), nullable=False, server_default=sa.true()))
    bind = op.get_bind()
    bind.execute(
        sa.text("UPDATE users SET takes_new_accounts = false WHERE id = CAST(:id AS uuid)"),
        {"id": _YASHVEER},
    )
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Who takes new accounts', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 5), "notes": json.dumps(_NOTES), "ids": json.dumps([]), "personas": json.dumps({})},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("users", "takes_new_accounts")
