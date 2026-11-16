"""What's new: Control panel tiles show their source or No source yet (Rakesh, 17 Nov).

Revision ID: 731
Revises: 730
Create Date: 2026-11-16

No schema change: a What's new row only. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "731"
down_revision = "730"
branch_labels = None
depends_on = None

VERSION = "v5.81-tilesource"
_NOTES = {
    "admin": "Every Results tile on the Control panel now shows where its number comes from, or says No source yet: it never shows zero for a number that is not there. New CRM record readers cover signals acted on and signals that led to meetings, customers with a recorded permission, numbers signed off, live case studies, reviews published, reference calls given, expansion pipeline and champions on an event list. Tiles for leads and ad cost per lead count through a lead source's Counted by rule. A tile that needs an event or a lead source asks you to pick it in Edit tiles and numbers.",
    "marketing": "Tile sources are on the Control panel, for marketing admins. Your own pages are unchanged.",
}
_SIMULATIONS = {"marketing-control-panel-tile-sources": ["admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Control panel tile sources', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 16), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
