"""Marketing, the third workspace's foundation (W0): the workspace column on campaigns, drafts, tasks, meetings and the bell accepts 'marketing'.

Nothing is moved and nobody is given the workspace yet: every existing row stays Sales or Partnerships, and the capability
``marketing_workspace`` is held by admins only (W1 opens it to the marketing team).

Revision ID: 546
Revises: 545
"""
from __future__ import annotations

from alembic import op

revision = "546"
down_revision = "545"
branch_labels = None
depends_on = None

TABLES = ("sequences", "enrollments", "outreach_draft", "engage_item", "tasks", "meetings", "notifications")


def upgrade() -> None:
    for name in TABLES:
        op.drop_constraint(f"ck_{name}_workspace", name, type_="check")
        op.create_check_constraint(f"ck_{name}_workspace", name, "workspace IN ('sales', 'partner', 'marketing')")


def downgrade() -> None:
    for name in reversed(TABLES):
        op.execute(f"UPDATE {name} SET workspace = 'sales' WHERE workspace = 'marketing'")
        op.drop_constraint(f"ck_{name}_workspace", name, type_="check")
        op.create_check_constraint(f"ck_{name}_workspace", name, "workspace IN ('sales', 'partner')")
