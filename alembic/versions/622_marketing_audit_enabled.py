"""One audit can be switched off on its own (Control panel audit settings screen).

Revision ID: 622
Revises: 621
Create Date: 2026-11-16

Schema only. Placeholder number: Build renumbers it onto its train. Idempotent and reversible.
"""
from alembic import op

revision = "622"
down_revision = "621"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE mp_audit ADD COLUMN IF NOT EXISTS enabled BOOLEAN NOT NULL DEFAULT true")


def downgrade() -> None:
    op.execute("ALTER TABLE mp_audit DROP COLUMN IF EXISTS enabled")
