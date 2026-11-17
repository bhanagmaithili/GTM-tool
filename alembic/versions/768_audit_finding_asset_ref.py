"""Audit findings carry the asset they are about and a screenshot link (X-10).

Revision ID: 768
Revises: 767
Create Date: 2026-11-17

Placeholder number: Build re-parents it onto its train. Idempotent.
"""
from alembic import op

revision = "768"
down_revision = "767"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE mp_finding ADD COLUMN IF NOT EXISTS asset_ref TEXT")
    op.execute("ALTER TABLE mp_finding ADD COLUMN IF NOT EXISTS screenshot_url TEXT")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_finding_asset_ref ON mp_finding (asset_ref) WHERE asset_ref IS NOT NULL")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_mp_finding_asset_ref")
    op.execute("ALTER TABLE mp_finding DROP COLUMN IF EXISTS screenshot_url")
    op.execute("ALTER TABLE mp_finding DROP COLUMN IF EXISTS asset_ref")
