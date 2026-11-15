"""Lead attribution (marketing M2): campaign, asset and UTM fields on the lead and, as first touch, on its account, prospect and deal.

Revision ID: 527
Revises: 526
Create Date: 2026-11-15

Four nullable JSONB columns, additive, nothing backfilled. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "527"
down_revision = "526"
branch_labels = None
depends_on = None

COLUMNS = (("inbound_leads", "attribution"), ("companies", "marketing_attribution"), ("contacts", "marketing_attribution"), ("deals", "marketing_attribution"))


def upgrade() -> None:
    for table, column in COLUMNS:
        op.execute(sa.text(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} JSONB"))


def downgrade() -> None:
    for table, column in COLUMNS:
        op.execute(sa.text(f"ALTER TABLE {table} DROP COLUMN IF EXISTS {column}"))
