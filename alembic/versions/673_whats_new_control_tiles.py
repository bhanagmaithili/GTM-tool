"""What's new: the Control panel can edit its Results tiles and keep outside-tool numbers (CP1f, 16 Nov).

Revision ID: 673
Revises: 672
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "673"
down_revision = "672"
branch_labels = None
depends_on = None

VERSION = "v5.61-ctrltiles"
_NOTES = {
    "admin": "On the Control panel you can now edit the Results tiles of a motion: change a tile's label, target and where its number comes from, add one or remove one. A tile can read the latest outside-tool number (type it in once with its source and the date it is true for, and the history is kept), the Search Console and LinkedIn uploads, or the ad spend from the ads exports; a tile typed by hand shows its source and as-of date on hover. Every change is logged in the Review log. Nothing is sent from here.",
    "marketing": "Marketing admins can now edit the Control panel's Results tiles and enter outside-tool numbers with their source and date. Your own uploads (Search Console, LinkedIn, ads exports) can feed those tiles, so you do not retype them.",
}
_SIMULATIONS = {"marketing-control-tiles": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel tiles and numbers', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
