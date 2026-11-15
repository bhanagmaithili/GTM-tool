"""Events during the event (Events P5, 15 Nov 2026): event leads, expected guests, debrief suggestions, brief drafts.

Revision ID: 534
Revises: 533
Create Date: 2026-11-15

Provisional number: Build renumbers it in landing order. New tables only, plus two Studio slots that ship DISABLED (events.debrief and
events.brief_pack, no agent ID), a What's new row, and one switch row (owner routing, OFF). No lead, account, deal or event is touched.
Idempotent: every statement tolerates a second run.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "534"
down_revision = "533"
branch_labels = None
depends_on = None

VERSION = "v5.01-event-day"
_NOTES = {
    "ae": "Events now has a phone screen for the booth: pick the event, type the person, company, hot, warm or cold and a note, and it saves as an event lead. It finds the account if we already have it and never creates an account, person or deal. After the day, the debrief screen lists the day's leads so you can set the rating, status and next step for each in one place. Nothing is sent.",
    "sdr": "Events now has a phone screen for the booth: pick the event, type the person, company, hot, warm or cold and a note, and it saves as an event lead. The debrief screen lists the day's leads so you can set the rating, status and next step for each in one place. Nothing is sent.",
    "admin": "New for events: a phone capture screen, an expected-guests list for the booth captain and an end-of-day debrief. An event lead is a Marketing inbound lead, so the Marketing funnel counts it. A switch (Settings, Events) sends event leads to the owner of the account instead of the rotation; it is off. The debrief and brief pack agents are off until you set an agent ID. A new permission, Capture and debrief event leads, controls who uses the screens.",
}
_SIMULATIONS = {"events-booth-capture": ["ae", "sdr", "admin"], "events-debrief": ["ae", "sdr", "admin"]}
_SLOTS = ("events.debrief", "events.brief_pack")


def _table(name: str, *columns, **kw):
    if not sa.inspect(op.get_bind()).has_table(name):
        op.create_table(name, *columns, **kw)


def _uuid_pk():
    return sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True)


def _ws():
    return sa.Column("workspace", sa.String, nullable=False, server_default="sales")


def _fk_event():
    return sa.Column("event_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)


def _user(name: str):
    return sa.Column(name, postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"))


def upgrade() -> None:
    bind = op.get_bind()
    _table(
        "event_lead_details",
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="CASCADE"), primary_key=True),
        _fk_event(),
        sa.Column("rating", sa.String(8)), _user("captured_by_id"), sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("source", sa.String(8), nullable=False, server_default="phone"), sa.Column("next_step", sa.Text), sa.Column("next_step_due", sa.Date),
        sa.Column("outcome", sa.String(20)), sa.Column("wave", sa.Integer, nullable=False, server_default="1"), sa.Column("attended", sa.Boolean),
        sa.Column("deal_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("deals.id", ondelete="SET NULL")), sa.Column("note", sa.Text), sa.Column("day", sa.Date), _ws(),
    )
    _table(
        "event_guests", _uuid_pk(), _fk_event(),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL")),
        sa.Column("prospect_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="SET NULL")),
        sa.Column("person", sa.String(240), nullable=False), _user("host_user_id"), sa.Column("time", sa.DateTime(timezone=True)), sa.Column("day", sa.Date),
        sa.Column("gift", sa.String(200)), sa.Column("gift_item_id", postgresql.UUID(as_uuid=True)), sa.Column("gift_given", sa.Boolean, nullable=False, server_default="false"),
        sa.Column("attended", sa.Boolean), sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="SET NULL")),
        sa.Column("note", sa.Text), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), _ws(),
    )
    _table(
        "event_during_settings", sa.Column("id", sa.Integer, primary_key=True), sa.Column("owner_routing_on", sa.Boolean, nullable=False, server_default="false"),
        _user("updated_by_id"), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    _table(
        "event_debrief_suggestions", _uuid_pk(), _fk_event(), sa.Column("run_id", postgresql.UUID(as_uuid=True)),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="CASCADE"), nullable=False, index=True), sa.Column("day", sa.Date),
        sa.Column("proposed", postgresql.JSONB, nullable=False, server_default="{}"), sa.Column("status", sa.String(12), nullable=False, server_default="proposed"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), _user("decided_by_id"), sa.Column("decided_at", sa.DateTime(timezone=True)), _ws(),
    )
    _table(
        "event_brief_drafts", _uuid_pk(), _fk_event(), sa.Column("run_id", postgresql.UUID(as_uuid=True)), _user("traveller_id"), sa.Column("traveller_name", sa.String),
        sa.Column("title", sa.String(300)), sa.Column("sections", postgresql.JSONB, nullable=False, server_default="[]"), sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), _ws(),
    )
    bind.execute(sa.text("CREATE INDEX IF NOT EXISTS ix_event_lead_details_event_day ON event_lead_details (event_id, day)"))
    bind.execute(sa.text("INSERT INTO event_during_settings (id, owner_routing_on) VALUES (1, false) ON CONFLICT (id) DO NOTHING"))
    for key in _SLOTS:
        bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"key": key})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events on the day', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key IN ('events.debrief', 'events.brief_pack')"))
    for table in ("event_brief_drafts", "event_debrief_suggestions", "event_during_settings", "event_guests", "event_lead_details"):
        bind.execute(sa.text(f"DROP TABLE IF EXISTS {table}"))
