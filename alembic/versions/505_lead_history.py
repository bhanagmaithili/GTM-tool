"""Lead history (R21 release 2, 14 Nov 2026): the lead_activity table, three new lead statuses, and a What's new row.

Revision ID: 505
Revises: 504
Create Date: 2026-11-14

New table only; the status check gains marketing_lead, converted and not_a_fit. No lead is changed and nothing is backfilled (history starts empty).
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "505"
down_revision = "504"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
OLD = "'pending', 'accepted', 'rejected', 'duplicate', 'test'"
NEW = "'pending', 'marketing_lead', 'converted', 'not_a_fit', 'accepted', 'rejected', 'duplicate', 'test'"
VERSION = "v5.20-lead-hist"
_NOTE = "Click a lead in Marketing inbound to see its history, in order: when it arrived, and every decision since. The inbox also filters by company, designation and date, and has tabs for Marketing leads, Converted and Not a fit (they fill as lead automation is switched on)."
_NOTES = {p: _NOTE for p in ("ae", "sdr", "admin", "annie")}
_SIMULATIONS = {"rep-lead-history": ["ae", "sdr"], "admin-lead-history": ["admin", "annie"]}


def upgrade() -> None:
    op.create_table(
        "lead_activity",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("lead_id", UUID, sa.ForeignKey("inbound_leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("summary", sa.Text, nullable=False),
        sa.Column("actor_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("agent", sa.String(60)),
        sa.Column("detail", postgresql.JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
    )
    op.create_index("ix_lead_activity_lead_at", "lead_activity", ["lead_id", "at"])
    op.drop_constraint("inbound_leads_status", "inbound_leads", type_="check")
    op.create_check_constraint("inbound_leads_status", "inbound_leads", f"status IN ({NEW})")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Lead history', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 14), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.execute("UPDATE inbound_leads SET status = 'pending' WHERE status IN ('marketing_lead', 'converted', 'not_a_fit')")
    op.drop_constraint("inbound_leads_status", "inbound_leads", type_="check")
    op.create_check_constraint("inbound_leads_status", "inbound_leads", f"status IN ({OLD})")
    op.drop_index("ix_lead_activity_lead_at", table_name="lead_activity")
    op.drop_table("lead_activity")
