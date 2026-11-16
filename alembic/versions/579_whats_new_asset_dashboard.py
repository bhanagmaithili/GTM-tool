"""What's new: the Asset dashboard (M2 phase 4, item 14; 16 Nov).

Revision ID: 579
Revises: 578
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind the migrations before it
on its train. Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "579"
down_revision = "578"
branch_labels = None
depends_on = None

VERSION = "v5.38-assetdash"
_MARKETING = (
    "The Lead attribution table on the Marketing dashboard can now group by Asset, so you can see which post, newsletter, community card, share kit or the ROI calculator brings leads that turn into demos and wins. "
    "Every row also shows Meetings (leads whose account has a meeting booked or held after the lead arrived) next to Demos, and Time to first touch: the median and the 90th percentile, counted from the lead arriving "
    "to the first call, email or LinkedIn touch. A new line under MQL accounts shows how many people (prospects) were added, and a deal in the pipeline lists shows the asset it came through. Nothing is sent, and nothing existing changes."
)
_ADMIN = (
    "The Marketing dashboard's Lead attribution table has a new Asset grouping (by the asset a lead's first touch matched, with the asset's title), a Meetings column beside Demos, and Time to first touch (median and 90th percentile hours, "
    "from arrival to the first outbound touch). MQL people (marketing prospects added) sits under MQL accounts, and marketing deal lists show the asset used. "
    "All of it is read-only, from data the CRM already holds; leads with no matching asset sit in the Not tracked row."
)
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"marketing-asset-dashboard": ["marketing"], "admin-asset-dashboard": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Asset dashboard', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
