"""Deal cycle cards clear on the rep's own activity (11 Nov 2026); What's new row.

Revision ID: 396
Revises: 395
Create Date: 2026-11-11

Three columns on each of deal_cycle_drafts and deal_cycle_documents (why it cleared, the activity, when), and the What's new row.
Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "396"
down_revision = "395"
branch_labels = None
depends_on = None

VERSION = "v4.79-actedon"
_NOTE = "A card in Review & send now goes away by itself once you have acted on that deal after it was made: you emailed the person (or anyone on the deal), logged a call or a note, a meeting was held, you moved the stage, or the deal itself was closed or put on hold. It moves to Sent with a line saying why, such as \"Ada emailed Dana on 6 Nov\". If it was cleared by mistake, press Reopen and it is back, and it stays until something new happens on the deal. Cards you ignored or snoozed are left as they are."
_NOTES = {"ae": _NOTE, "sdr": _NOTE, "partner": _NOTE, "admin": _NOTE}
_SIMULATIONS = {"rep-card-cleared-by-activity": ["ae", "sdr", "partner", "admin"]}
TABLES = ("deal_cycle_drafts", "deal_cycle_documents")
_STATUSES = "'draft', 'needs_pricing', 'approved', 'sending', 'sent', 'skipped', 'failed', 'sent_gmail'"


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("resolved_reason", sa.Text(), nullable=True))
        op.add_column(table, sa.Column("resolved_activity_id", UUID(as_uuid=True), nullable=True))
        op.add_column(table, sa.Column("resolved_at", sa.DateTime(), nullable=True))
    op.add_column("deal_cycle_settings", sa.Column("clear_on_activity", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.drop_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", type_="check")
    op.create_check_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", f"status IN ({_STATUSES}, 'resolved')")
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Cards clear when you act on the deal', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 11), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    op.execute("UPDATE deal_cycle_drafts SET status = 'skipped' WHERE status = 'resolved'")
    op.drop_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", type_="check")
    op.create_check_constraint("ck_deal_cycle_drafts_status", "deal_cycle_drafts", f"status IN ({_STATUSES})")
    op.drop_column("deal_cycle_settings", "clear_on_activity")
    for table in TABLES:
        for column in ("resolved_at", "resolved_activity_id", "resolved_reason"):
            op.drop_column(table, column)
