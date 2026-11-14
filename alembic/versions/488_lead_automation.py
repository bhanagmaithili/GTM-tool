"""Lead automation (R21 release 3, 14 Nov 2026): the switches table (all off), the marketing.location slot (off), and a What's new row.

Revision ID: 488
Revises: 487
Create Date: 2026-11-14

Nothing runs after this migration: every switch is off and the slot has no ID or webhook until an admin sets it up. No lead is touched.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "488"
down_revision = "487"
branch_labels = None
depends_on = None

VERSION = "v5.21-lead-auto"
_NOTES = {"admin": "Settings has a new Lead automation card with switches for qualifying new leads, looking up where a lead's person is, and accepting fit leads to an SDR by territory. All are OFF; turn them on only after the qualification and location agents are set up. A lead marked Not a fit by the agent can be overturned by an approver, and the lead's history shows who did it.", "annie": "Settings has a new Lead automation card with switches for qualifying new leads, looking up where a lead's person is, and accepting fit leads to an SDR by territory. All are OFF; turn them on only after the qualification and location agents are set up. A lead marked Not a fit by the agent can be overturned by an approver, and the lead's history shows who did it."}
_SIMULATIONS = {"admin-lead-automation": ["admin", "annie"]}


def upgrade() -> None:
    op.create_table(
        "lead_automation",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("qualify_on", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("location_on", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("auto_accept_on", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("chat_post_on", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("active_since", sa.DateTime(timezone=True)),
        sa.Column("exa_daily_cap", sa.Integer, nullable=False, server_default="100"),
        sa.Column("exa_alert_at", sa.Integer, nullable=False, server_default="80"),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO lead_automation (id) VALUES (1) ON CONFLICT DO NOTHING"))
    bind.execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('marketing.location', 'workflow', NULL, false, '') ON CONFLICT (key) DO NOTHING"))
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Lead automation', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM studio_job_slots WHERE key = 'marketing.location'"))
    op.drop_table("lead_automation")
