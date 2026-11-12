"""Aliases of any connected mailbox: an alias can hang off an outreach inbox, and the What's new note (12 Nov).

Revision ID: 430
Revises: 429
Create Date: 2026-11-12

Rakesh, 12 Nov: "we also need to add aliases support for beaconli.com as well. Right now the support is only there for beacon.li."

Schema: outreach_inbox gains send_via_inbox_id, the outreach inbox (its own Google login) an alias sends through. send_via_mailbox_id
stays for an alias of a mailbox from Settings > Connections; one of the two is set. Nullable, no backfill, no existing row changes.
An inbox that has aliases cannot be deleted from under them (rows are disconnected, never deleted, today).
Data: a What's new row only. Number and parent from CRM Agent.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "430"
down_revision = "429"
branch_labels = None
depends_on = None

VERSION = "v4.92-alias-any"
_REP = (
    "Aliases now work for every mailbox you have connected, not only your beacon.li one. If you connected a second mailbox in Settings, Connections "
    "(one on beaconli.com, say), or you have an outreach inbox with its own Google sign-in, the send-as aliases Gmail has for it are found and listed "
    "under My outreach inboxes. Press Use this alias to turn one on. Each alias shows the mailbox it sends through, and shares that mailbox's daily limit."
)
_ADMIN = (
    _REP + " In Settings, Inboxes, each alias row names the mailbox it sends through. The daily limit across aliases stays per mailbox: "
    "the limit in Settings, Outreach for a mailbox from Connections, and the inbox's own limit for an outreach inbox and its aliases together."
)
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _ADMIN}
_SIMULATIONS = {"rep-alias-any-mailbox": ["ae", "sdr", "partner"], "admin-alias-any-mailbox": ["admin"]}


def upgrade() -> None:
    op.add_column("outreach_inbox", sa.Column("send_via_inbox_id", UUID(as_uuid=True), sa.ForeignKey("outreach_inbox.id"), nullable=True))
    op.create_index("ix_outreach_inbox_send_via_inbox", "outreach_inbox", ["send_via_inbox_id"], postgresql_where=sa.text("send_via_inbox_id IS NOT NULL"))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 12), "title": "Aliases for every mailbox you have connected", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_index("ix_outreach_inbox_send_via_inbox", table_name="outreach_inbox")
    op.drop_column("outreach_inbox", "send_via_inbox_id")
