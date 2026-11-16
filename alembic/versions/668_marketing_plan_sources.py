"""The Control panel's lead sources (CP1c).

Revision ID: 668
Revises: 667
Create Date: 2026-11-16

Schema only. The number is a placeholder until Build renumbers it onto its train (it follows CP1b's two migrations). Idempotent and reversible.
"""
from alembic import op

revision = "668"
down_revision = "667"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE IF NOT EXISTS mp_source ("
               "id UUID PRIMARY KEY, motion_id UUID NOT NULL REFERENCES mp_motion(id) ON DELETE CASCADE, source VARCHAR(200) NOT NULL, capture_method TEXT,"
               " reaches_crm VARCHAR(8) NOT NULL DEFAULT 'no', attribution_key VARCHAR(200), note TEXT, sort_order INTEGER NOT NULL DEFAULT 0,"
               " import_key VARCHAR(64) UNIQUE, created_at TIMESTAMP NOT NULL DEFAULT now())")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_source_motion_id ON mp_source (motion_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mp_source")
