"""Every Signado delivery as it arrived, Signado's extra fields on a signal, and What's new for the Signado webhook.

Revision ID: 236
Revises: 235
Create Date: 2026-11-03

New things only: a table of deliveries (kept 90 days, so a mapping fix can replay them), one nullable column, and one release row.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "236"
down_revision = "235"
branch_labels = None
depends_on = None

VERSION = "v4.3-signado"
_ADMIN = (
    "Signado's leads now arrive in the CRM by its signed webhook. Settings → Agents & Workflows shows when the last delivery came and how many leads were stored, "
    "or what went wrong. A lead at an account we already have shows on that account."
)
_NOTES = {
    "admin": _ADMIN,
    "annie": "Sourcing → Signals: a new account candidate from Signado now has Add as account, which adds it the usual way and moves its signal onto it. "
    "One marked do not target is refused.",
}
_SIMULATIONS = {"annie-signals-add": ["annie", "admin"]}


def upgrade() -> None:
    op.create_table(
        "signado_delivery",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.Column("event", sa.String(40), nullable=True),
        # signature, secret_header, bad_signature or no_signature.
        sa.Column("verified", sa.String(16), nullable=False),
        sa.Column("headers", JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("body", JSONB, nullable=True),
        sa.Column("body_text", sa.Text(), nullable=True),
        sa.Column("size", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("leads", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("stored", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("duplicates", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("needs_mapping", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("candidates", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error", sa.Text(), nullable=True),
    )
    op.create_index("ix_signado_delivery_received_at", "signado_delivery", ["received_at"])
    op.add_column("intent_signal", sa.Column("extra", JSONB, nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Signado leads in the CRM', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 3), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.drop_column("intent_signal", "extra")
    op.drop_index("ix_signado_delivery_received_at", table_name="signado_delivery")
    op.drop_table("signado_delivery")
