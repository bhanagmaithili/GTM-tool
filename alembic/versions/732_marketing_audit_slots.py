"""Marketing audits: slot name, schedule, named owner, community scout watch list (X-7).

Revision ID: 732
Revises: 731
Create Date: 2026-11-17

Placeholder number: Build re-parents it onto its train. Idempotent. Existing audits get only their slot name; their schedule stays manual until an admin sets one. Nothing is switched on.
"""
import sqlalchemy as sa
from alembic import op

revision = "732"
down_revision = "731"
branch_labels = None
depends_on = None

_SLOTS = {
    "site": ("marketing.audit.site", "weekly", 0),
    "capture": ("marketing.audit.capture", "before_event", None),
    "recotap_signals": ("marketing.abm.recotap_signals", "daily", None),
    "list_reconcile": ("marketing.abm.list_reconcile", "weekly", 0),
}


def upgrade() -> None:
    op.execute("ALTER TABLE mp_audit ADD COLUMN IF NOT EXISTS slot VARCHAR(80)")
    op.execute("ALTER TABLE mp_audit ADD COLUMN IF NOT EXISTS schedule VARCHAR(16) NOT NULL DEFAULT 'manual'")
    op.execute("ALTER TABLE mp_audit ADD COLUMN IF NOT EXISTS schedule_day INTEGER")
    op.execute("ALTER TABLE mp_audit ADD COLUMN IF NOT EXISTS owner_user_id UUID REFERENCES users(id) ON DELETE SET NULL")
    op.execute("ALTER TABLE mp_audit ADD COLUMN IF NOT EXISTS watch TEXT")
    bind = op.get_bind()
    for key, (slot, schedule, day) in _SLOTS.items():
        bind.execute(sa.text("UPDATE mp_audit SET slot = :s WHERE key = :k AND slot IS NULL"), {"s": slot, "k": key})


def downgrade() -> None:
    for col in ("watch", "owner_user_id", "schedule_day", "schedule", "slot"):
        op.execute(f"ALTER TABLE mp_audit DROP COLUMN IF EXISTS {col}")
