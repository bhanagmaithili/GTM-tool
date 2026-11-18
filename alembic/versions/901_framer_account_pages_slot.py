"""The Framer slot for Account pages: one slot row, OFF.

Revision ID: 901
Revises: 900
Create Date: 2026-11-18

No schema change and nothing existing changes. No What's new row (paused). The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "901"
down_revision = "900"
branch_labels = None
depends_on = None

KEY = "marketing.framer_account_pages"


def upgrade() -> None:
    op.get_bind().execute(sa.text("INSERT INTO content_publish_slots (key, enabled, settings) VALUES (:key, false, '{}'::jsonb) ON CONFLICT DO NOTHING"), {"key": KEY})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM content_publish_slots WHERE key = :key"), {"key": KEY})
