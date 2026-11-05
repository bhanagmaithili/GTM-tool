"""Mail and meetings not clearly an account's are private to the people on them; Rakesh's mailbox isn't read (Rakesh, 4 Nov, train 19).

Revision ID: 278
Revises: 293
Create Date: 2026-11-04

The rule is read-time (gtm.modules.mailboxes.privacy). This migration deletes and rewrites no activity, meeting or alert,
and nothing already synced from Rakesh's mailbox: what it holds stays in the data, under the same read-time rule as
everyone's mail. It replaces 284's private_mailboxes (map only, for Rakesh and John) with ``unsynced_mailboxes``, one row of
the people whose mailbox and calendar aren't read at all: Rakesh only ("ignore mine completely"), matched by the address
the Deal cycle settings give for him. John's mailbox syncs as everyone's does. The downgrade puts private_mailboxes back
as 284 seeded it (Rakesh and John, from the same settings) and drops unsynced_mailboxes.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "278"
down_revision = "293"
branch_labels = None
depends_on = None

VERSION = "v4.36-own-mail"
_ALL = (
    "Email and meetings with an account's people are shared with everyone on the account, as before. Anything else (personal, "
    "investor or internal mail, and meetings with nobody from an account) shows only to the people on it. Replies to you "
    "follow the same rule, and AI write-ups use only what's shared. Last-touch dates still count everything."
)
_ADMIN = (
    f"{_ALL} Analytics follows the same rule: a meeting or email counts in the numbers, and shows in their lists, only when "
    "it's clearly an account's, so meeting counts can drop where internal meetings used to be counted."
)
_NOTES = {"ae": _ALL, "sdr": _ALL, "admin": _ADMIN}
_ADDRESS = "SELECT lower(trim(e)) FROM deal_cycle_settings s, unnest(ARRAY[{}]) AS e WHERE e IS NOT NULL AND trim(e) <> ''"


def _one_row_of(name: str, emails: str) -> None:
    op.create_table(
        name,
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_ids", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name=f"{name}_one_row"),
    )
    op.get_bind().execute(sa.text(
        f"INSERT INTO {name} (id, user_ids) SELECT 1, COALESCE(jsonb_agg(DISTINCT u.id::text), '[]'::jsonb) FROM users u WHERE lower(u.email) IN ({_ADDRESS.format(emails)})"
    ))  # fmt: skip


def upgrade() -> None:
    _one_row_of("unsynced_mailboxes", "s.rakesh_email")
    op.drop_table("private_mailboxes")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Only your own email and meetings', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    _one_row_of("private_mailboxes", "s.rakesh_email, s.john_email")
    op.drop_table("unsynced_mailboxes")
