"""Event logistics: travellers, booth checklist, goodies inventory and allocations, shipments, promotion, on-site tests (15 Nov).

Revision ID: 562
Revises: 520
Create Date: 2026-11-15

Seven new tables that point at events(id), each with a ``workspace`` column (default Sales) for Partnerships later. The default lists
(travel items, the booth checklist, on-site tests) live in code, so nothing is seeded here. One Studio job slot, events.goodies_qty (an
agent, OFF, no agent ID yet), and a What's new row. The number is provisional: Build renumbers it onto its train and re-parents it.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "562"
down_revision = "520"
branch_labels = None
depends_on = None

VERSION = "v5.30-evlogist"
SLOT = "events.goodies_qty"
_MARKETING = (
    "An event's page now has Travel, Booth, Goodies and shipments, and Promotion sections. Travel shows one row per traveller with flights, visa, hotel, local transport, forex and the event pass "
    "each marked pending, done or not needed, with a note and a cost. Booth lists every item a booth needs, including those the organiser's package covers (marked covered by the package, never hidden), "
    "each as have, covered by the package, to buy or to ship, with a quantity and a cost in its own currency. Goodies keeps one standing inventory (item, how many, SF or India office, condition, "
    "reusable) apart from what each event takes, and names the guest each premium gift is for. Shipments record from, to, carrier, tracking and arrival, with return labels. Promotion lists the posts, ads, "
    "emails, landing page, website tag and signatures with an owner and a date. On-site tests record that the meeting QR code, scanner licences and phone capture were tried. Nothing is sent and nothing "
    "is bought from here; it is a list. An alert, off until switched on, tells you four weeks before an event if its goodies are more than the inventory holds."
)
_REP = (
    "An event's page now shows who is travelling and the booth, goodies and shipping status, so you can see whether the booth is ready before you go. Nothing changes in your accounts, "
    "deals or sequences."
)
_ADMIN = _MARKETING + " The permission is Run event logistics in Roles & permissions; marketing roles have it by default and everyone else can read. A new Studio job, events.goodies_qty, ships off with no agent set."
_NOTES = {"ae": _REP, "sdr": _REP, "admin": _ADMIN, "annie": _MARKETING}
_SIMULATIONS = {"rep-event-logistics": ["ae", "sdr"], "admin-event-logistics": ["admin", "annie"]}


def _base(*extra: sa.Column) -> list[sa.Column]:
    return [
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("event_id", UUID(as_uuid=True), sa.ForeignKey("events.id", ondelete="CASCADE"), nullable=False),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        *extra,
    ]


def _now() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now())


def _upd() -> sa.Column:
    return sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now())


def _money(prefix: str = "amount") -> list[sa.Column]:
    return [sa.Column(prefix, sa.Numeric(12, 2)), sa.Column("currency", sa.String(3)), sa.Column("vat_included", sa.Boolean())]


def _index(table: str) -> None:
    op.create_index(f"ix_{table}_event_id", table, ["event_id"])


def upgrade() -> None:
    op.create_table(
        "event_travellers",
        *_base(
            sa.Column("user_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("international", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("region", sa.String(20)),
            sa.Column("items", sa.JSON(), nullable=False, server_default="{}"),
            _now(), _upd(),
        ),
        sa.UniqueConstraint("event_id", "user_id", name="uq_event_travellers_event_user"),
    )
    _index("event_travellers")
    op.create_table(
        "event_booth_items",
        *_base(
            sa.Column("item_group", sa.String(24), nullable=False), sa.Column("key", sa.String(48)), sa.Column("name", sa.String(200), nullable=False),
            sa.Column("status", sa.String(20)), sa.Column("qty", sa.Integer(), nullable=False, server_default="1"), *_money(),
            sa.Column("supplier", sa.String(120)), sa.Column("note", sa.Text()), sa.Column("sort", sa.Integer(), nullable=False, server_default="0"), _now(), _upd(),
        ),
    )
    _index("event_booth_items")
    op.create_table(
        "goodies_inventory",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("workspace", sa.String(16), nullable=False, server_default="sales"),
        sa.Column("item", sa.String(200), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False, server_default="swag"),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("location", sa.String(16), nullable=False),
        sa.Column("condition", sa.String(12), nullable=False, server_default="good"),
        sa.Column("reusable", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("unit_amount", sa.Numeric(12, 2)), sa.Column("currency", sa.String(3)), sa.Column("note", sa.Text()), _upd(),
    )
    op.create_table(
        "event_goodies_alloc",
        *_base(
            sa.Column("item_id", UUID(as_uuid=True), sa.ForeignKey("goodies_inventory.id", ondelete="CASCADE"), nullable=False),
            sa.Column("qty", sa.Integer(), nullable=False, server_default="1"), sa.Column("assigned_guest", sa.String(200)), sa.Column("given_at", sa.DateTime()), _now(),
        ),
    )
    _index("event_goodies_alloc")
    op.create_table(
        "event_shipments",
        *_base(
            sa.Column("from_place", sa.String(200)), sa.Column("to_place", sa.String(200)), sa.Column("carrier", sa.String(120)), sa.Column("tracking", sa.String(120)),
            sa.Column("eta", sa.Date()), sa.Column("status", sa.String(12), nullable=False, server_default="planned"), sa.Column("items", sa.Text()),
            sa.Column("return_label", sa.Boolean(), nullable=False, server_default=sa.false()), *_money(), _now(), _upd(),
        ),
    )
    _index("event_shipments")
    op.create_table(
        "event_promotions",
        *_base(
            sa.Column("type", sa.String(12), nullable=False), sa.Column("title", sa.String(200)), sa.Column("link", sa.Text()),
            sa.Column("status", sa.String(12), nullable=False, server_default="planned"),
            sa.Column("owner_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("due_at", sa.DateTime()), _now(), _upd(),
        ),
    )
    _index("event_promotions")
    op.create_table(
        "event_onsite_checks",
        *_base(
            sa.Column("key", sa.String(32)), sa.Column("name", sa.String(200), nullable=False), sa.Column("status", sa.String(12), nullable=False, server_default="pending"),
            sa.Column("tested_at", sa.DateTime()), sa.Column("tested_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")), sa.Column("note", sa.Text()), _now(),
        ),
    )
    _index("event_onsite_checks")
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:key, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"key": SLOT})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, :title, CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 15), "title": "Event travel, booth, goodies and shipping", "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = :key"), {"key": SLOT})
    for table in ("event_onsite_checks", "event_promotions", "event_shipments", "event_goodies_alloc", "goodies_inventory", "event_booth_items", "event_travellers"):
        op.drop_table(table)
