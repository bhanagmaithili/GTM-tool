"""Event foundation (Events P1, 15 Nov 2026): event type, stage and cost, stage history, approvals, documents, checklists, payables (provision only).

Revision ID: 532
Revises: 531
Create Date: 2026-11-15

Provisional number: Build renumbers it in landing order. Nothing runs after this migration: the events.checklist slot is off, every event
switch lives in event settings and defaults off, no payable is ever created by code, and no event or lead is touched (existing events
become type tradeshow, status Proposed). Needs 531 (users.function, a list of a member's functions). Idempotent: every statement tolerates a second run.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "532"
down_revision = "531"
branch_labels = None
depends_on = None

VERSION = "v5.00-events"
_NOTES = {
    "ae": "There's a new Events page in the menu. Each event has a stage (Proposed, Qualified, Quoted, Approved, Confirmed, Done), its approvals, documents and a checklist. Nothing is sent from it. Ask for a small approval (booth, shipping, gifts, travel) with an amount from the event.",
    "sdr": "There's a new Events page in the menu. Each event has a stage, approvals, documents and a checklist. Nothing is sent from it.",
    "marketing": "Events now has its own page. Open an event to see its stage, ask for approvals with an amount, attach the quote and agreement, and work the checklist. An event can't be Confirmed without finance's approval and its agreement attached.",
    "admin": "Events has its own page, with a stage, approvals in an order you choose (Settings, Events), documents, a checklist and a weekly status. Everything that could notify anyone is off until you switch it on. A new permission, Create and edit events, controls who adds events.",
}
_SIMULATIONS = {"events-page": ["ae", "sdr", "marketing", "admin"]}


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
    for statement in (
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS type varchar(16) NOT NULL DEFAULT 'tradeshow'",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS status varchar(16) NOT NULL DEFAULT 'Proposed'",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS organiser varchar",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS city varchar",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS booth_options jsonb",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS expected_cost_cents bigint",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS currency varchar(3) NOT NULL DEFAULT 'USD'",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS owner_id uuid REFERENCES users(id) ON DELETE SET NULL",
        "ALTER TABLE events ADD COLUMN IF NOT EXISTS workspace varchar NOT NULL DEFAULT 'sales'",
    ):
        bind.execute(sa.text(statement))
    _table("event_status_history", _uuid_pk(), _fk_event(), sa.Column("from_status", sa.String(16)), sa.Column("to_status", sa.String(16), nullable=False), _user("changed_by_id"),
           sa.Column("changed_at", sa.DateTime, nullable=False, server_default=sa.func.now()), sa.Column("reason", sa.Text), sa.Column("source", sa.String), _ws())
    _table("event_approvals", _uuid_pk(), _fk_event(), sa.Column("kind", sa.String(16), nullable=False), sa.Column("status", sa.String(16), nullable=False, server_default="waiting"),
           sa.Column("step", sa.Integer, nullable=False, server_default="0"), sa.Column("chain", postgresql.JSONB, nullable=False, server_default="[]"), sa.Column("amount_cents", sa.BigInteger),
           sa.Column("currency", sa.String(3), nullable=False, server_default="USD"), sa.Column("description", sa.Text), sa.Column("note", sa.Text), sa.Column("outcome", sa.String(20)),
           _user("requested_by_id"), sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()), sa.Column("decided_at", sa.DateTime), _ws())
    _table("event_approval_decisions", _uuid_pk(), sa.Column("approval_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("event_approvals.id", ondelete="CASCADE"), nullable=False, index=True),
           sa.Column("step", sa.Integer, nullable=False), _user("decided_by_id"), sa.Column("decision", sa.String(20), nullable=False), sa.Column("reason", sa.Text),
           sa.Column("decided_at", sa.DateTime, nullable=False, server_default=sa.func.now()), _ws())
    _table("event_documents", _uuid_pk(), _fk_event(), sa.Column("kind", sa.String(16), nullable=False), sa.Column("filename", sa.String(500), nullable=False), sa.Column("content_type", sa.String),
           sa.Column("drive_file_id", sa.String), sa.Column("drive_web_view_link", sa.Text), _user("uploaded_by_id"), sa.Column("uploaded_by_name", sa.String),
           sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()), sa.Column("archived_at", sa.DateTime), _ws())
    _table("event_checklist_templates", _uuid_pk(), sa.Column("type", sa.String(16), nullable=False), sa.Column("stage", sa.String(16), nullable=False), sa.Column("key", sa.String(64), nullable=False),
           sa.Column("label", sa.Text, nullable=False), sa.Column("group", sa.String), sa.Column("offset_days", sa.Integer), sa.Column("owner_function", sa.String(24)),
           sa.Column("required", sa.Boolean, nullable=False, server_default="false"), sa.Column("owner_kind", sa.String(10), nullable=False, server_default="marketing"),
           sa.Column("sort", sa.Integer, nullable=False, server_default="0"), _ws())
    _table("event_checklist_items", _uuid_pk(), _fk_event(), sa.Column("stage", sa.String(16), nullable=False), sa.Column("group", sa.String), sa.Column("label", sa.Text, nullable=False),
           sa.Column("status", sa.String(20), nullable=False, server_default="pending"), sa.Column("required", sa.Boolean, nullable=False, server_default="false"), _user("owner_id"),
           sa.Column("due_date", sa.Date), sa.Column("organiser_deadline", sa.Date), sa.Column("template_key", sa.String(64)), sa.Column("owner_kind", sa.String(10), nullable=False, server_default="marketing"), sa.Column("owner_function", sa.String(24)),
           sa.Column("sort", sa.Integer, nullable=False, server_default="0"), _user("done_by_id"), sa.Column("done_at", sa.DateTime), sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()), _ws())
    _table("event_checklist_item_history", _uuid_pk(), sa.Column("item_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("event_checklist_items.id", ondelete="CASCADE"), nullable=False, index=True), _fk_event(),
           sa.Column("kind", sa.String(16), nullable=False), sa.Column("from_value", sa.String), sa.Column("to_value", sa.String), sa.Column("comment", sa.Text), _user("actor_id"), sa.Column("source", sa.String(16)),
           sa.Column("ref", sa.String), sa.Column("at", sa.DateTime, nullable=False, server_default=sa.func.now()), _ws())
    bind.execute(sa.text("CREATE UNIQUE INDEX IF NOT EXISTS ux_event_checklist_item_key ON event_checklist_items (event_id, template_key) WHERE template_key IS NOT NULL"))
    _table("event_payables", _uuid_pk(), _fk_event(), sa.Column("amount_cents", sa.BigInteger, nullable=False), sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
           sa.Column("due_date", sa.Date), sa.Column("agreement_doc_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("event_documents.id", ondelete="SET NULL")), sa.Column("external_ref", sa.String),
           sa.Column("status", sa.String(16), nullable=False, server_default="pending"), sa.Column("sent_at", sa.DateTime), sa.Column("paid_at", sa.DateTime), sa.Column("confirmation_ref", sa.String),
           sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()), _ws())
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('events.checklist', 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"))
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Events', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = 'events.checklist'"))
    for table in ("event_payables", "event_checklist_item_history", "event_checklist_items", "event_checklist_templates", "event_documents", "event_approval_decisions", "event_approvals", "event_status_history"):
        bind.execute(sa.text(f"DROP TABLE IF EXISTS {table}"))
    for column in ("type", "status", "organiser", "city", "booth_options", "expected_cost_cents", "currency", "owner_id", "workspace"):
        bind.execute(sa.text(f"ALTER TABLE events DROP COLUMN IF EXISTS {column}"))
