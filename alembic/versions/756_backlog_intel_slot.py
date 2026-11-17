"""Marketing backlog (X-8): the Studio idea slot, seeded OFF, and a plain index on the answer's key.

Revision ID: 756
Revises: 755
Create Date: 2026-11-17

The slot ``marketing.intel_suggest`` is an agent slot seeded disabled and with no Studio ID: nothing is asked and no Studio run is spent until Rakesh sets the ID and switches it on in Settings.
One Studio answer makes many items that share its key, so the key's unique index becomes a plain one. The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op

revision = "756"
down_revision = "755"
branch_labels = None
depends_on = None

SLOT = "marketing.intel_suggest"


def upgrade() -> None:
    op.drop_index("uq_marketing_backlog_idempotency", table_name="marketing_backlog_items")
    op.create_index("ix_marketing_backlog_idempotency", "marketing_backlog_items", ["channel_id", "idempotency_key"])
    op.get_bind().execute(sa.text("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES (:k, 'agent', NULL, false, '') ON CONFLICT (key) DO NOTHING"), {"k": SLOT})


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM studio_job_slots WHERE key = :k"), {"k": SLOT})
    # The key's index stays a plain one: one answer made many items that share it, so recreating the unique index would fail on any database that has agent items (the table itself goes with 747).
