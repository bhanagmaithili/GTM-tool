"""Accounts: version column for optimistic concurrency, and row audit history.

Additive. ``version`` defaults to 1 and is bumped by ``gtm_bump_version()``
whenever any writer changes the row, legacy code included, so the rebuilt
record page can detect a conflicting edit and answer 409.
Bulky machine-written JSON columns stay out of the audit diff.

Revision ID: 156
Revises: 155
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op

revision = "156"
down_revision = "155"
branch_labels = None
depends_on = None

AUDIT_IGNORED = (
    "updated_at",
    "version",
    "enrichment_cache",
    "enrichment_sources",
    "intent_signals",
    "prospecting_profile",
    "outreach_plan",
)


def upgrade() -> None:
    op.add_column("companies", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.execute(
        "CREATE TRIGGER trg_companies_version BEFORE UPDATE ON companies "
        "FOR EACH ROW EXECUTE FUNCTION gtm_bump_version()"
    )
    ignored = ", ".join(f"'{column}'" for column in AUDIT_IGNORED)
    op.execute(
        "CREATE TRIGGER trg_companies_audit AFTER INSERT OR UPDATE OR DELETE ON companies "
        f"FOR EACH ROW EXECUTE FUNCTION gtm_audit_row({ignored})"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_companies_audit ON companies")
    op.execute("DROP TRIGGER IF EXISTS trg_companies_version ON companies")
    op.drop_column("companies", "version")
