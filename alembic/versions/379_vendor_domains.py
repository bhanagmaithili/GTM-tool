"""workspace_settings.vendor_domains: our own vendors, lawyers and advisors, never an account in the daily account-meetings post.

Revision ID: 379
Revises: 378
Create Date: 2026-11-10

Seeded with Treelife (our legal firm) from its own CRM row, so no domain is typed here. Number from Deploy.
"""
import sqlalchemy as sa
from alembic import op

revision = "379"
down_revision = "378"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("workspace_settings", sa.Column("vendor_domains", sa.JSON(), nullable=False, server_default="[]"))
    op.execute(
        "UPDATE workspace_settings SET vendor_domains = COALESCE(("
        "SELECT to_json(array_agg(DISTINCT lower(domain))) FROM companies "
        "WHERE lower(name) LIKE 'treelife%' AND domain IS NOT NULL AND domain <> ''), '[]'::json) WHERE id = 1"
    )


def downgrade() -> None:
    op.drop_column("workspace_settings", "vendor_domains")
