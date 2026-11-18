"""The YouTube video publish slot (option B: a person uploads, the CRM watches), OFF, and its What's new row.

Revision ID: 894
Revises: 893
Create Date: 2026-11-18

The slot is seeded OFF. A What's new row for Marketing and admin. Nothing is uploaded or sent by the CRM. The number is a placeholder until Build renumbers it onto its train.
Idempotent: the slot and the row are skipped if already there.
"""
import json
import uuid
from datetime import datetime

import sqlalchemy as sa
from alembic import op

revision = "894"
down_revision = "893"
branch_labels = None
depends_on = None

SLOT = "marketing.youtube_publish"
VERSION = "v5.99-ytwatch"
_NOTES = {
    "marketing": "A video that is fully approved now asks you to upload it on our YouTube channel and paste its link on the piece. The CRM uploads nothing. It watches that video and marks the piece posted when YouTube says it is public.",
    "admin": "Publish slots has a YouTube video slot, off until you turn it on. It needs the YouTube connection switched on in Settings > Integrations, and you can save the channel address it opens for uploads. It only reads: it never uploads or changes a video.",
}
_SIMULATIONS = {"marketing-youtube-watch": ["marketing"], "admin-youtube-watch": ["admin"]}


def upgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("INSERT INTO content_publish_slots (key, enabled, settings) VALUES (:key, false, '{}'::jsonb) ON CONFLICT DO NOTHING"), {"key": SLOT})
    bind.execute(
        sa.text(
            "INSERT INTO release (id, version, released_at, title, notes_by_persona, simulation_ids, simulation_personas, required) "
            "VALUES (:id, :version, :at, 'Videos: upload, then watch', CAST(:notes AS jsonb), CAST(:ids AS jsonb), CAST(:personas AS jsonb), false) ON CONFLICT DO NOTHING"
        ),
        {"id": uuid.uuid4(), "version": VERSION, "at": datetime(2026, 11, 18), "notes": json.dumps(_NOTES), "ids": json.dumps(list(_SIMULATIONS)), "personas": json.dumps(_SIMULATIONS)},
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.execute(sa.text("DELETE FROM release WHERE version = :version"), {"version": VERSION})
    bind.execute(sa.text("DELETE FROM content_publish_slots WHERE key = :key"), {"key": SLOT})
