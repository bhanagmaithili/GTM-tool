"""Deal cycle cards can be ignored (with a reason) or snoozed (to a day, with an optional remark), and What's new (10 Nov).

Revision ID: 390
Revises: 386
Create Date: 2026-11-10

Number from Deploy's file.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "390"
down_revision = "386"
branch_labels = None
depends_on = None

TABLES = ("deal_cycle_drafts", "deal_cycle_documents")
VERSION = "v4.74-setaside"
_REP = "Every card on the Deal cycle tab now has Ignore and Snooze. Ignore asks why, and takes the card off for good. Snooze asks for a day, and a remark if you want one, and the card comes back on that day. A snoozed card isn't counted and its reminders start again when it returns."
_NOTES = {"ae": _REP, "sdr": _REP, "partner": _REP, "admin": _REP}
_SIMULATIONS = {"rep-deal-card-set-aside": ["ae", "sdr", "partner", "admin"]}


def upgrade() -> None:
    for table in TABLES:
        op.add_column(table, sa.Column("ignore_reason", sa.Text(), nullable=True))
        op.add_column(table, sa.Column("ignored_by_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True))
        op.add_column(table, sa.Column("ignored_at", sa.DateTime(), nullable=True))
        op.add_column(table, sa.Column("snoozed_until", sa.DateTime(), nullable=True))
        op.add_column(table, sa.Column("snooze_note", sa.Text(), nullable=True))
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Ignore or snooze a Deal cycle card', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 10), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    for table in TABLES:
        for column in ("snooze_note", "snoozed_until", "ignored_at", "ignored_by_id", "ignore_reason"):
            op.drop_column(table, column)
