"""Pilot flag for the rebuilt app shell.

The new navigation, command palette and account menu wrap every page, classic
ones included, so they roll out on their own flag rather than with a module.

Revision ID: 155
Revises: 154
Create Date: 2026-10-27
"""
from alembic import op

revision = "155"
down_revision = "154"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO feature_flags (key, description)
        VALUES ('shell_v2', 'Rebuilt app shell: navigation, command palette, notifications (pilot).')
        ON CONFLICT (key) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM feature_flags WHERE key = 'shell_v2'")
