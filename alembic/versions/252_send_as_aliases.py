"""Send-as aliases (spec 49 Phase B): an outreach identity can be an alias of the rep's own mailbox, and What's new for it.

Revision ID: 252
Revises: 251
Create Date: 2026-11-03

outreach_inbox gains kind (mailbox, today's separate Google login, or alias), send_via_mailbox_id (the main mailbox that sends an
alias), send_as_address (the From, equal to email for a mailbox), from_name (the display name from Gmail's sendAs) and
alias_verified_at. outreach_draft gains chosen_inbox_id, a rep's choice of From on a card. Every inbox today is a mailbox, so the
backfill sets kind and send_as_address and nothing else changes.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "252"
down_revision = "251"
branch_labels = None
depends_on = None

VERSION = "v4.21-aliases"
_REPS = (
    "You can now send outreach from an alias of your beacon.li mailbox, such as you@beaconli.com, with no second Google login. "
    "Settings > My outreach inboxes > Use an alias of my beacon.li mailbox lists the aliases Gmail has verified on an outreach domain. "
    "Each alias has its own cap, warm-up and counts, and replies come back to your main inbox, where the CRM reads them. "
    "In Review & send each email shows its From. With more than one, the From is chosen for you (the address they've already heard from, "
    "else the one with most left today), and you change it only to override."
)
_NOTES = {
    "ae": _REPS,
    "sdr": _REPS,
    "admin": (
        "Reps can add send-as aliases of their beacon.li mailbox as outreach identities. An alias counts toward the inboxes per rep, "
        "and has its own cap, ramp, counts and bounce pause, which never pauses the main mailbox. Settings > Outreach has a new limit, "
        "outreach per main mailbox per day across its aliases (40 to start). Mail a rep writes themselves never counts against it."
    ),
}
_SIMULATIONS = {"rep-alias-send": ["ae", "sdr", "admin"], "rep-alias-replies": ["ae", "sdr", "admin"]}


def upgrade() -> None:
    op.add_column("outreach_inbox", sa.Column("kind", sa.String(8), nullable=False, server_default="mailbox"))
    op.add_column("outreach_inbox", sa.Column("send_via_mailbox_id", UUID(as_uuid=True), sa.ForeignKey("user_email_connections.id", ondelete="SET NULL"), nullable=True))
    op.add_column("outreach_inbox", sa.Column("send_as_address", sa.String(320), nullable=True))
    op.add_column("outreach_inbox", sa.Column("from_name", sa.String(255), nullable=True))
    op.add_column("outreach_inbox", sa.Column("alias_verified_at", sa.DateTime(), nullable=True))
    op.execute("UPDATE outreach_inbox SET send_as_address = email WHERE send_as_address IS NULL")
    op.create_check_constraint("ck_outreach_inbox_kind", "outreach_inbox", "kind IN ('mailbox', 'alias')")
    op.create_index("ix_outreach_inbox_send_via_mailbox", "outreach_inbox", ["send_via_mailbox_id"], postgresql_where=sa.text("kind = 'alias'"))
    op.add_column("outreach_draft", sa.Column("chosen_inbox_id", UUID(as_uuid=True), sa.ForeignKey("outreach_inbox.id", ondelete="SET NULL"), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Send outreach from an alias', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("outreach_draft", "chosen_inbox_id")
    op.drop_index("ix_outreach_inbox_send_via_mailbox", table_name="outreach_inbox")
    op.drop_constraint("ck_outreach_inbox_kind", "outreach_inbox", type_="check")
    op.drop_column("outreach_inbox", "alias_verified_at")
    op.drop_column("outreach_inbox", "from_name")
    op.drop_column("outreach_inbox", "send_as_address")
    op.drop_column("outreach_inbox", "send_via_mailbox_id")
    op.drop_column("outreach_inbox", "kind")
