"""The Control panel's Review log and plan-change audit trail (CP1b).

Revision ID: 618
Revises: 617
Create Date: 2026-11-16

Schema only. The number is a placeholder until Build renumbers it onto its train (it follows CP1a's two migrations). Idempotent and reversible.
"""
from alembic import op

revision = "618"
down_revision = "617"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE IF NOT EXISTS mp_log ("
               "id UUID PRIMARY KEY, motion_id UUID NOT NULL REFERENCES mp_motion(id) ON DELETE CASCADE, at TIMESTAMP NOT NULL DEFAULT now(),"
               " by_user_id UUID REFERENCES users(id) ON DELETE SET NULL, kind VARCHAR(20) NOT NULL, text TEXT NOT NULL)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_log_motion_id ON mp_log (motion_id)")
    op.execute("CREATE TABLE IF NOT EXISTS mp_trail ("
               "id UUID PRIMARY KEY, motion_id UUID NOT NULL REFERENCES mp_motion(id) ON DELETE CASCADE, record_kind VARCHAR(20) NOT NULL, record_id UUID NOT NULL,"
               " at TIMESTAMP NOT NULL DEFAULT now(), by_user_id UUID REFERENCES users(id) ON DELETE SET NULL, action VARCHAR(20) NOT NULL, field VARCHAR(60),"
               " old_value TEXT, new_value TEXT)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_trail_motion_id ON mp_trail (motion_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_trail_record_id ON mp_trail (record_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mp_trail")
    op.execute("DROP TABLE IF EXISTS mp_log")
