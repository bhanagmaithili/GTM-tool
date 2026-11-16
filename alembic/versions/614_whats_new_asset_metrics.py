"""What's new: asset and author metrics (M2 phase 3, item 3; 16 Nov).

Revision ID: 614
Revises: 613
Create Date: 2026-11-16

No schema change and no data change: a What's new row only. The number and parent are placeholders: Build re-parents it behind 577 on its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "614"
down_revision = "613"
branch_labels = None
depends_on = None

VERSION = "v5.39-assetmet"
_MARKETING = (
    "The Assets and tracked links card on the Marketing dashboard now has Asset metrics. Upload a Search Console pages export or a LinkedIn analytics export, "
    "check the preview, and the clicks and impressions land on the matching asset by its address. Rows that match no asset are listed with the reason, and nothing is dropped. "
    "Uploading the same week again replaces it, it never doubles. You can also type a week's numbers for one asset or author, and log the messages a post brought in. "
    "Nothing is sent to anyone, and nothing existing changes."
)
_ADMIN = (
    "Marketing can now upload Search Console and LinkedIn analytics exports (Marketing dashboard, Assets and tracked links card, Asset metrics). Rows are matched to assets by "
    "their address (host and path; https or http, www, query, fragment and a trailing slash are ignored) and kept per week, source and metric, so a re-upload replaces the week. "
    "Unmatched and unreadable rows are listed on the upload with a reason. Manual weekly numbers and an inbound-messages quick log are stored the same way. "
    "Only marketing roles and admins can read or write these routes."
)
_NOTES = {"marketing": _MARKETING, "admin": _ADMIN}
_SIMULATIONS = {"marketing-asset-metrics": ["marketing"], "admin-asset-metrics": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Asset metrics', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
