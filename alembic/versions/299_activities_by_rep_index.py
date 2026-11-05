"""Indexes for a rep's activity history: their activities newest first, and Aircall calls credited to them by name.

Revision ID: 299
Revises: 298
Create Date: 2026-11-05

Built CONCURRENTLY, so the activities table isn't locked while they build. No data changes.
"""
from alembic import op

revision = "299"
down_revision = "298"
branch_labels = None
depends_on = None

INDEXES = (
    ("ix_activities_created_by_created_at", "activities (created_by_id, created_at DESC)", ""),
    (
        "ix_activities_aircall_agent_created_at",
        "activities (lower(aircall_user_name), created_at DESC)",
        " WHERE created_by_id IS NULL AND type = 'call'",
    ),
)


def upgrade() -> None:
    with op.get_context().autocommit_block():
        for name, on, where in INDEXES:
            op.execute(f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {on}{where}")


def downgrade() -> None:
    with op.get_context().autocommit_block():
        for name, _, _ in reversed(INDEXES):
            op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
