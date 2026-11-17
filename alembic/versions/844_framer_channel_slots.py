"""The Framer channel slots for Comparison pages and Blog articles: two slot rows, OFF.

Revision ID: 844
Revises: 843
Create Date: 2026-11-18

Nothing existing changes (Pillar pages keeps marketing.framer_publish). No What's new row of its own: an admin sees two more cards on Publish slots, covered by the Framer
channels release. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "844"
down_revision = "843"
branch_labels = None
depends_on = None

SLOTS = ("marketing.framer_comparison", "marketing.framer_articles")


def upgrade() -> None:
    for key in SLOTS:
        op.get_bind().execute(sa.text("INSERT INTO content_publish_slots (key, enabled, settings) VALUES (:key, false, '{}'::jsonb) ON CONFLICT DO NOTHING"), {"key": key})


def downgrade() -> None:
    for key in SLOTS:
        op.get_bind().execute(sa.text("DELETE FROM content_publish_slots WHERE key = :key"), {"key": key})
