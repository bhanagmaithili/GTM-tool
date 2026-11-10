"""Which provider fills which contact field, and what each provider call spent.

Revision ID: 384
Revises: 383
Create Date: 2026-11-10

``enrichment_settings`` is one row (the provider order per field, defaults in code, the MoltSets availability numbers and who is told when a provider fails). ``enrichment_provider_calls`` has one row per provider call per field, with the
provider's own credits, so the spend per provider can be read. Number from Deploy.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "384"
down_revision = "383"
branch_labels = None
depends_on = None

VERSION = "v4.83-providers"
_NOTE = "New for admins: Settings → Integrations shows which provider fills each contact field and what each has spent. MoltSets is asked first for a phone, email and LinkedIn address; when it has no data, errors or is out of tokens, Apollo fills what is still blank, and you are told when that happens. You can set the phone-token floor, the hourly MoltSets limit and who hears about a failure."
_NOTES = {"admin": _NOTE}
_SIMULATIONS = {"admin-provider-spend": ["admin"]}


def upgrade() -> None:
    op.create_table(
        "enrichment_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider_order", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("phone_token_floor", sa.Integer(), nullable=False, server_default="10"),
        sa.Column("records_per_hour", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("alert_emails", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("blocked", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_table(
        "enrichment_provider_calls",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("at", sa.DateTime(), nullable=False),
        sa.Column("provider", sa.String(24), nullable=False),
        sa.Column("field", sa.String(24), nullable=False),
        sa.Column("contact_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("credits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("estimated", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("triggered_by_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index("ix_enrichment_provider_calls_at", "enrichment_provider_calls", ["at"])
    op.create_index("ix_enrichment_provider_calls_contact_id", "enrichment_provider_calls", ["contact_id"])
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Provider order and spend', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_table("enrichment_provider_calls")
    op.drop_table("enrichment_settings")
