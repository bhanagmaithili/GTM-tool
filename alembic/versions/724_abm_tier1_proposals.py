"""Propose Tier 1 changes (C25-1): the suggestions table.

Revision ID: 724
Revises: 723
Create Date: 2026-11-17

Placeholder number: Build re-parents it onto its train. Idempotent. No data change: suggestions change no tier.
"""
import sqlalchemy as sa
from alembic import op

revision = "724"
down_revision = "723"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS abm_tier1_proposal (
            id UUID PRIMARY KEY,
            run_id UUID REFERENCES mp_audit_run(id) ON DELETE SET NULL,
            action VARCHAR(8) NOT NULL,
            company_id UUID REFERENCES companies(id) ON DELETE CASCADE,
            account_name VARCHAR(300) NOT NULL,
            domain VARCHAR(300),
            replaces_id UUID REFERENCES companies(id) ON DELETE SET NULL,
            reason TEXT NOT NULL,
            evidence_url TEXT,
            status VARCHAR(10) NOT NULL DEFAULT 'pending',
            reason_hash VARCHAR(40),
            decided_by_id UUID REFERENCES users(id) ON DELETE SET NULL,
            decided_at TIMESTAMP,
            created_at TIMESTAMP NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_abm_tier1_proposal_run_id ON abm_tier1_proposal (run_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_abm_tier1_proposal_status ON abm_tier1_proposal (status)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS abm_tier1_proposal")
