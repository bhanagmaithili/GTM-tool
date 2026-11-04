"""Private mailboxes, and a reply told only to people on the email (Rakesh, 4 Nov: "Map only, hide content"; Bhavya's bell).

Revision ID: 284
Revises: 276
Create Date: 2026-11-04

One settings row, ``private_mailboxes``: whose mailbox only maps mail to its deal and account (gtm.modules.mailboxes.privacy).
It's seeded with the CRM users the Deal cycle settings name as Rakesh and John (``deal_cycle_settings.rakesh_email`` and
``john_email``), matched to ``users`` by address. Adding or removing someone later is a one-line migration on ``user_ids``.
Nothing else is written: what those mailboxes logged before stays, and the rule applies as it's read.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "284"
down_revision = "276"
branch_labels = None
depends_on = None

VERSION = "v4.34-privmail"
_ALL = (
    "Email is now private to the people on it. A reply alert goes only to people who were on that email, and older alerts about "
    "threads you weren't on are gone from your bell and Inbox. Mail from Rakesh's and John's mailboxes still links to its deal and "
    "account, but shows to everyone else only as \"Email from a private mailbox\", with the date and the people on it."
)
_NOTES = {"ae": _ALL, "sdr": _ALL, "admin": _ALL}


def upgrade() -> None:
    op.create_table(
        "private_mailboxes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_ids", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="private_mailboxes_one_row"),
    )
    bind = op.get_bind()
    bind.execute(sa.text(
        "INSERT INTO private_mailboxes (id, user_ids) SELECT 1, COALESCE(jsonb_agg(DISTINCT u.id::text), '[]'::jsonb) FROM users u "
        "WHERE lower(u.email) IN (SELECT lower(trim(e)) FROM deal_cycle_settings s, unnest(ARRAY[s.rakesh_email, s.john_email]) AS e WHERE e IS NOT NULL AND trim(e) <> '')"
    ))  # fmt: skip
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Email is private to the people on it', CAST(:notes AS jsonb), '[]'::jsonb, '{}'::jsonb, false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 4), "notes": json.dumps(_NOTES)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_table("private_mailboxes")
