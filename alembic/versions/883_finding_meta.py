"""Audit findings keep what the claims audit said about them (18 Nov).

Revision ID: 883
Revises: 882
Create Date: 2026-11-18

Adds one nullable JSONB column, ``mp_finding.meta``: {issue, excerpt, customer, approved_alternative}. Additive. The number is a placeholder until Build renumbers it onto its train. Idempotent.
"""

from alembic import op

revision = "883"
down_revision = "882"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE mp_finding ADD COLUMN IF NOT EXISTS meta JSONB")


def downgrade() -> None:
    op.execute("ALTER TABLE mp_finding DROP COLUMN IF EXISTS meta")
