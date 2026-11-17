"""What's new: the Control panel Standard reads publish, status and measure for pages (Rakesh, Channel 1, 17 Nov).

Revision ID: 835
Revises: 834
Create Date: 2026-11-18

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "835"
down_revision = "834"
branch_labels = None
depends_on = None

VERSION = "v5.99-pillarstd"
_NOTES = {
    "admin": "On the Control panel, the Standard for a channel now reads three more things from the CRM. Publish: a page was staged in the tool and a person made it live. Status: the tool's status was read back automatically, not typed. Measure: the weekly Google sync wrote numbers for the pages of the channel in the last 30 days. Each point says why in words, and the matching build gates (G6, G7, G8) follow. Where no publish slot is on, they still say Not built.",
    "marketing": "Marketing admins now see on the Control panel whether a channel's pages have been staged and made live, whether their status was read back, and whether Google numbers arrived for them.",
}
_SIMULATIONS = {"marketing-control-pillar-standard": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel: Standard reads pages', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
