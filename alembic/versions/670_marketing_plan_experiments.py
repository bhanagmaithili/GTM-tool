"""The Control panel's experiments (CP1e).

Revision ID: 670
Revises: 669
Create Date: 2026-11-16

Schema only (mp_experiment). The number is a placeholder until Build renumbers it onto its train. Idempotent and reversible.
"""
from alembic import op

revision = "670"
down_revision = "669"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE IF NOT EXISTS mp_experiment ("
               "id UUID PRIMARY KEY, motion_id UUID NOT NULL REFERENCES mp_motion(id) ON DELETE CASCADE, channel_id UUID REFERENCES mp_channel(id) ON DELETE SET NULL,"
               " hypothesis TEXT NOT NULL, change TEXT, starts_on DATE, ends_on DATE, metric VARCHAR(300), result TEXT, decision VARCHAR(20),"
               " owner_user_id UUID REFERENCES users(id) ON DELETE SET NULL, created_at TIMESTAMP NOT NULL DEFAULT now(), updated_at TIMESTAMP NOT NULL DEFAULT now())")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_experiment_motion_id ON mp_experiment (motion_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_experiment_channel_id ON mp_experiment (channel_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mp_experiment")
