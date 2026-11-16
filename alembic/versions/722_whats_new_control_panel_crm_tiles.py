"""What's new: Control panel Results tiles can count CRM records (Rakesh, 17 Nov).

Revision ID: 722
Revises: 721
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "722"
down_revision = "721"
branch_labels = None
depends_on = None

VERSION = "v5.79-crmtiles"
_NOTES = {
    "admin": "Results tiles on the Control panel can now count CRM records: Tier 1 accounts approved and engaged, meetings with Tier 1 accounts, open Tier 1 pipeline, customers with approved numbers, customers we may name, reference customers and expansion plays. Pick CRM records as the tile's source and choose what it counts; nothing is typed. A number that cannot be worked out, such as pipeline in two currencies, shows no value instead of zero.",
    "marketing": "CRM record tiles are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-crm-tiles": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel CRM record tiles', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
