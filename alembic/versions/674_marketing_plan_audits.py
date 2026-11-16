"""The Control panel's audits: the audit list, each run and what each run found (CP1d).

Revision ID: 674
Revises: 673
Create Date: 2026-11-16

Schema only. The number is a placeholder until Build renumbers it onto its train. Idempotent and reversible.
"""
from alembic import op

revision = "674"
down_revision = "673"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TABLE IF NOT EXISTS mp_audit ("
               "id UUID PRIMARY KEY, key VARCHAR(60) NOT NULL UNIQUE, motion_id UUID REFERENCES mp_motion(id) ON DELETE SET NULL, name VARCHAR(200) NOT NULL,"
               " kind VARCHAR(12) NOT NULL DEFAULT 'studio', agent_id VARCHAR(64), mode VARCHAR(60), channel VARCHAR(200), blocked_reason VARCHAR(200),"
               " sort_order INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMP NOT NULL DEFAULT now())")
    op.execute("CREATE TABLE IF NOT EXISTS mp_audit_run ("
               "id UUID PRIMARY KEY, audit_id UUID NOT NULL REFERENCES mp_audit(id) ON DELETE CASCADE, status VARCHAR(12) NOT NULL DEFAULT 'running',"
               " started_by_id UUID REFERENCES users(id) ON DELETE SET NULL, started_at TIMESTAMP NOT NULL DEFAULT now(), ended_at TIMESTAMP,"
               " summary TEXT, error TEXT, found INTEGER NOT NULL DEFAULT 0, new_found INTEGER NOT NULL DEFAULT 0, fixed INTEGER NOT NULL DEFAULT 0, output JSONB)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_audit_run_audit_id ON mp_audit_run (audit_id)")
    op.execute("CREATE TABLE IF NOT EXISTS mp_finding ("
               "id UUID PRIMARY KEY, audit_id UUID NOT NULL REFERENCES mp_audit(id) ON DELETE CASCADE, run_id UUID REFERENCES mp_audit_run(id) ON DELETE SET NULL,"
               " last_run_id UUID REFERENCES mp_audit_run(id) ON DELETE SET NULL, fingerprint VARCHAR(64) NOT NULL, title VARCHAR(300) NOT NULL, detail TEXT,"
               " channel VARCHAR(200), severity VARCHAR(12) NOT NULL DEFAULT 'medium', status VARCHAR(12) NOT NULL DEFAULT 'open', detail_hash VARCHAR(40),"
               " task_id UUID, flagged BOOLEAN NOT NULL DEFAULT false, first_seen_at TIMESTAMP NOT NULL DEFAULT now(), last_seen_at TIMESTAMP NOT NULL DEFAULT now(),"
               " closed_at TIMESTAMP, closed_by_id UUID REFERENCES users(id) ON DELETE SET NULL, UNIQUE (audit_id, fingerprint))")
    op.execute("CREATE INDEX IF NOT EXISTS ix_mp_finding_audit_id ON mp_finding (audit_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS mp_finding")
    op.execute("DROP TABLE IF EXISTS mp_audit_run")
    op.execute("DROP TABLE IF EXISTS mp_audit")
