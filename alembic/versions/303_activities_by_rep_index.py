"""An index for a rep's activity history: Aircall calls nobody made in the CRM, credited to their agent by name.

Revision ID: 303
Revises: 298
Create Date: 2026-11-05

A rep's own activities already have one: 093's ix_activities_created_by_created on (created_by_id, created_at DESC), which
this neither adds again nor ever drops. Built CONCURRENTLY, so the activities table isn't locked while it builds.
No data changes.
"""
from alembic import op

revision = "303"
down_revision = "298"
branch_labels = None
depends_on = None

NAME = "ix_activities_aircall_agent_created_at"


def upgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(
            f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {NAME} ON activities (lower(aircall_user_name), created_at DESC) "
            "WHERE created_by_id IS NULL AND type = 'call'"
        )


def downgrade() -> None:
    with op.get_context().autocommit_block():
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {NAME}")
