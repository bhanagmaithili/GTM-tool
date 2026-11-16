"""Community watch list and the answer check (W1).

Revision ID: 760
Revises: 727
Create Date: 2026-11-17

A new table (the watch list) and five nullable/defaulted columns on community_cards. Nothing is switched on and no existing row changes meaning:
an answered card that already exists is "not_checked", which the CRM shows as not checked, never as verified. Placeholder number: Build re-parents it. Idempotent.
"""
from alembic import op

revision = "760"
down_revision = "727"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE IF NOT EXISTS community_watch ("
        "id UUID PRIMARY KEY, name VARCHAR(200) NOT NULL UNIQUE, kind VARCHAR(16) NOT NULL, url TEXT NOT NULL, keywords TEXT, "
        "answerer_role VARCHAR(24), answerer_user_id UUID REFERENCES users(id) ON DELETE SET NULL, active BOOLEAN NOT NULL DEFAULT true, "
        "created_by_id UUID REFERENCES users(id) ON DELETE SET NULL, created_at TIMESTAMP NOT NULL DEFAULT now(), updated_at TIMESTAMP NOT NULL DEFAULT now())"
    )
    op.execute("ALTER TABLE community_cards ADD COLUMN IF NOT EXISTS verify_status VARCHAR(12) NOT NULL DEFAULT 'not_checked'")
    op.execute("ALTER TABLE community_cards ADD COLUMN IF NOT EXISTS verify_run_id UUID")
    op.execute("ALTER TABLE community_cards ADD COLUMN IF NOT EXISTS verify_note TEXT")
    op.execute("ALTER TABLE community_cards ADD COLUMN IF NOT EXISTS verify_checked_at TIMESTAMP")
    op.execute("ALTER TABLE community_cards ADD COLUMN IF NOT EXISTS watch_id UUID")
    op.execute("CREATE INDEX IF NOT EXISTS ix_community_cards_verify ON community_cards (verify_status)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_community_cards_verify")
    for col in ("watch_id", "verify_checked_at", "verify_note", "verify_run_id", "verify_status"):
        op.execute(f"ALTER TABLE community_cards DROP COLUMN IF EXISTS {col}")
    op.execute("DROP TABLE IF EXISTS community_watch")
