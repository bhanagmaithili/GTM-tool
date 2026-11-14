"""Marketing engagement signals: one row per sender event_id (M3, 15 Nov 2026).

Revision ID: 524
Revises: 520
Create Date: 2026-11-15

Adds a partial unique index so a retried marketing event is stored once. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "524"
down_revision = "520"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("uq_intent_signal_marketing_key", "intent_signal", ["signal_key"], unique=True, postgresql_where=sa.text("source = 'marketing'"))


def downgrade() -> None:
    op.drop_index("uq_intent_signal_marketing_key", table_name="intent_signal")
