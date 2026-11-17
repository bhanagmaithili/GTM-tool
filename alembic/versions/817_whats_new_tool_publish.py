"""What's new: an approved LinkedIn post, newsletter or pitch shows where it stands in its tool, with its button; admins switch the publish slots (X-2 screen).

Revision ID: 817
Revises: 816
Create Date: 2026-11-17

No schema change: a What's new row only (a NEW row; nothing shipped is edited). The number is a placeholder until Build renumbers it onto its train.
Idempotent: the row is skipped if the version is already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "817"
down_revision = "816"
branch_labels = None
depends_on = None

VERSION = "v5.88-toolpub"
_NOTES = {
    "marketing": "An approved LinkedIn post, newsletter issue or pitch now shows where it stands in its tool, in the tool's own words, with a button named for what it does (for example Post to LinkedIn now, or Send a test to the internal address) and Refresh status. Each button acts on that one piece. Nothing is posted until its owner clicks, and while a tool is switched off you post by hand as before.",
    "admin": "Publish slots (open it from a piece's tool card): switch each tool on or off, see whether it is connected, and keep its non-secret settings. Turning one on asks first: external sends are held until Rakesh approves, and keys stay in Settings > Integrations. Every slot starts off.",
}
_SIMULATIONS = {"marketing-tool-publish": ["marketing", "admin"]}


def upgrade() -> None:
    op.get_bind().execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Publish to a tool from the piece', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 17), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
