"""Event accounts (Events P2): the account list for an event, its imports, event sequences, the booth schedule, and the event meeting type's column.

Revision ID: 535
Revises: 534
Create Date: 2026-11-15

Provisional number: Build renumbers it onto the train. New tables only, plus nullable ``enrollments.event_id`` and ``meetings.event_id``. Nothing runs and nothing is sent:
an import is a person's action, a sequence started from an event still needs the rep's approval at every step, and no account or deal is ever created by these tables.
Every table carries a ``workspace`` (default 'sales') for Partnerships later.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "535"
down_revision = "534"
branch_labels = None
depends_on = None

VERSION = "v5.30-evlists"
_AE = "Events have an account list. On an event, import companies from a spreadsheet: the preview shows which already exist in the CRM (matched by domain or name, never duplicated), which are new to Beacon, which are already prospected, in an open deal or customers, and who owns each. Set the AE and SDR per company, start a reviewed sequence for one group (every step still waits for your approval), and see the booth schedule with booth meetings. A booth meeting never creates a deal; a demo booked after it still does."
_SDR = _AE
_ADMIN = _AE + " The event_accounts_unowned alert rule (off until you switch it on in Settings → Alerts) tells the people going when an event is within four weeks (changeable) and a company has no AE or SDR."
_ANNIE = "Events have an account list you can import from past attendees or sponsors. Each company is matched to an existing account without making duplicates, grouped by what Beacon already knows, and given an owner. You can start a reviewed sequence for a group; reps approve every step."
_NOTES = {"ae": _AE, "sdr": _SDR, "admin": _ADMIN, "annie": _ANNIE}
_SIMULATIONS = {"events-account-list": ["ae", "sdr", "admin", "annie"], "events-booth-schedule": ["ae", "sdr", "admin"]}


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def _ws() -> sa.Column:
    return sa.Column("workspace", sa.String(16), nullable=False, server_default="sales")


def upgrade() -> None:
    op.create_table(
        "event_imports", _uuid("id", primary_key=True), _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False), _ws(),
        sa.Column("filename", sa.String), sa.Column("rows", sa.Integer, nullable=False, server_default="0"), sa.Column("matched", sa.Integer, nullable=False, server_default="0"),
        sa.Column("unmatched", sa.Integer, nullable=False, server_default="0"), sa.Column("added", sa.Integer, nullable=False, server_default="0"), sa.Column("already_there", sa.Integer, nullable=False, server_default="0"),
        _uuid("created_by_id", sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "event_accounts", _uuid("id", primary_key=True), _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False), _ws(),
        _uuid("account_id", sa.ForeignKey("companies.id", ondelete="SET NULL")), sa.Column("raw_name", sa.String), sa.Column("raw_domain", sa.String),
        sa.Column("match_kind", sa.String(12), nullable=False, server_default="none"), _uuid("suggested_account_id", sa.ForeignKey("companies.id", ondelete="SET NULL")),
        sa.Column("source", sa.String(16), nullable=False, server_default="import"), sa.Column("attending", sa.Boolean, nullable=False, server_default=sa.true()), sa.Column("role", sa.String(20)),
        _uuid("import_id", sa.ForeignKey("event_imports.id", ondelete="SET NULL")), _uuid("owner_ae_id", sa.ForeignKey("users.id", ondelete="SET NULL")), _uuid("owner_sdr_id", sa.ForeignKey("users.id", ondelete="SET NULL")),
        _uuid("created_by_id", sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("uq_event_accounts_account", "event_accounts", ["event_id", "account_id", "workspace"], unique=True, postgresql_where=sa.text("account_id IS NOT NULL"))
    op.create_index("ix_event_accounts_event", "event_accounts", ["event_id"])
    op.create_table(
        "event_sequences", _uuid("id", primary_key=True), _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False), _ws(), sa.Column("group_key", sa.String(32), nullable=False),
        _uuid("sequence_id", sa.ForeignKey("sequences.id", ondelete="CASCADE"), nullable=False), sa.Column("people_enrolled", sa.Integer, nullable=False, server_default="0"), sa.Column("people_left_out", sa.Integer, nullable=False, server_default="0"),
        _uuid("started_by_id", sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("started_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("event_id", "group_key", "sequence_id", "workspace", name="uq_event_sequences"),
    )
    op.create_table(
        "event_booth_slots", _uuid("id", primary_key=True), _uuid("event_id", sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False), _ws(),
        sa.Column("starts_at", sa.DateTime, nullable=False), sa.Column("ends_at", sa.DateTime, nullable=False), _uuid("host_user_id", sa.ForeignKey("users.id", ondelete="SET NULL")),
        _uuid("meeting_id", sa.ForeignKey("meetings.id", ondelete="SET NULL")), _uuid("account_id", sa.ForeignKey("companies.id", ondelete="SET NULL")), sa.Column("confirmed_at", sa.DateTime), sa.Column("note", sa.Text),
        _uuid("created_by_id", sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_event_booth_slots_event", "event_booth_slots", ["event_id", "starts_at"])
    op.add_column("enrollments", _uuid("event_id", sa.ForeignKey("events.id", ondelete="SET NULL")))
    op.add_column("meetings", _uuid("event_id", sa.ForeignKey("events.id", ondelete="SET NULL")))
    bind = op.get_bind()
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Event lists', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("meetings", "event_id")
    op.drop_column("enrollments", "event_id")
    op.drop_table("event_booth_slots")
    op.drop_table("event_sequences")
    op.drop_table("event_accounts")
    op.drop_table("event_imports")
