"""What's new: the Motion A gap list on the Marketing Calendar page (16 Nov).

Revision ID: 678
Revises: 677
Create Date: 2026-11-16

No schema change: a What's new row only. Provisional number; Build renumbers it.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "678"
down_revision = "677"
branch_labels = None
depends_on = None

VERSION = "v5.62-gaplist"
_NOTES = {
    "admin": "Marketing, Calendar now has a Motion A gap list: upload the Search Console Queries or Pages CSV (28 days), check it, store it, and the page lists the non-branded queries and pages with at least 50 impressions at position 8 to 30, or under 1% CTR in the top 10, each with SEO or AEO and owner Vinay. Make brief turns a row into a brief for Vinay on the calendar. Nothing is sent.",
    "marketing": "Calendar has a Motion A gap list. Upload the Search Console Queries or Pages CSV, and see the queries and pages that sit just off page one or get few clicks in the top 10. Make brief creates a brief for Vinay in one press.",
}
_SIMULATIONS = {"marketing-gap-list": ["marketing"], "admin-gap-list": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Motion A gap list', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
