"""What's new: Marketing menu: Sales shows only Accounts, Prospects and the marketing pages (Rakesh, 16 Nov).

Revision ID: 574
Revises: 573
Create Date: 2026-11-15

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "574"
down_revision = "573"
branch_labels = None
depends_on = None

VERSION = "v5.37-mktview"
_NOTES = {
    "marketing": "In the Sales workspace you now see only Accounts, Prospects, Marketing inbound, the Marketing dashboard, the Data room and Pricing, and Accounts and Prospects are for looking, not changing. Your own pages (My day, Dashboard, Marketing inbound, Events, Training) are in the Marketing workspace. Sales pages that are not yours, such as the pipeline, meetings, sequences and the sales plan, are no longer open to you.",
    "admin": "People in the marketing roles now see only Accounts, Prospects, Marketing inbound, the Marketing dashboard, the Data room and Pricing of Sales. The server refuses their changes to Sales data from any workspace and their reads of the sales-only tools.",
}
_SIMULATIONS = {"marketing-sales-view": ["marketing"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Marketing menu', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
