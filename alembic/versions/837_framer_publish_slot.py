"""The Framer publish slot (website pages as drafts in the Framer CMS): one slot row, OFF.

Revision ID: 837
Revises: 836
Create Date: 2026-11-18

Nothing existing changes. No What's new row: nothing people see changes until an admin switches the slot on (its card and release come with the Framer card step).
The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "837"
down_revision = "836"
branch_labels = None
depends_on = None

SLOT = "marketing.framer_publish"


def upgrade() -> None:
    op.get_bind().execute(sa.text("INSERT INTO content_publish_slots (key, enabled, settings) VALUES (:key, false, '{}'::jsonb) ON CONFLICT DO NOTHING"), {"key": SLOT})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM content_publish_slots WHERE key = :key"), {"key": SLOT})
