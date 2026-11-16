"""Sequences get an audience (inbound or outbound); sequences named inbound are backfilled as inbound.

Revision ID: 692
Revises: 691
Create Date: 2026-11-16

settings is JSONB: no schema change. Everything else reads as outbound. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "692"
down_revision = "691"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE sequences SET settings = COALESCE(settings, '{}'::jsonb) || '{\"audience\": \"inbound\"}'::jsonb WHERE name ILIKE '%inbound%' AND NOT (COALESCE(settings, '{}'::jsonb) ? 'audience')"))


def downgrade() -> None:
    op.get_bind().execute(sa.text("UPDATE sequences SET settings = settings - 'audience' WHERE settings ? 'audience'"))
