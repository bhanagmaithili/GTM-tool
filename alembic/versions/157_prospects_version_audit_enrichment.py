"""Prospects: version column, row audit history, and prospect enrichment runs.

Additive, like 153 for accounts. ``contacts.version`` is bumped by
``gtm_bump_version()`` on any change (legacy writers included), so the rebuilt
prospect page can refuse a stale edit with 409. Columns that automation
rewrites constantly (open/click counters, Instantly baselines, the generated
sequence plan in enrichment_data) stay out of the history.

``enrichment_runs`` now records runs for a prospect as well as an account.

Revision ID: 157
Revises: 156
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "157"
down_revision = "156"
branch_labels = None
depends_on = None

AUDIT_IGNORED = (
    "updated_at",
    "version",
    "enrichment_data",
    "email_open_count",
    "email_click_count",
    "email_last_opened_at",
    "instantly_open_baseline",
    "instantly_click_baseline",
    "conversation_starter",
    "personalization_notes",
    "talking_points",
)


def upgrade() -> None:
    op.add_column("contacts", sa.Column("version", sa.Integer(), nullable=False, server_default="1"))
    op.execute(
        "CREATE TRIGGER trg_contacts_version BEFORE UPDATE ON contacts "
        "FOR EACH ROW EXECUTE FUNCTION gtm_bump_version()"
    )
    ignored = ", ".join(f"'{column}'" for column in AUDIT_IGNORED)
    op.execute(
        "CREATE TRIGGER trg_contacts_audit AFTER INSERT OR UPDATE OR DELETE ON contacts "
        f"FOR EACH ROW EXECUTE FUNCTION gtm_audit_row({ignored})"
    )

    op.add_column(
        "enrichment_runs",
        sa.Column("prospect_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE")),
    )
    op.alter_column("enrichment_runs", "account_id", nullable=True)
    op.create_check_constraint(
        "ck_enrichment_runs_subject", "enrichment_runs", "account_id IS NOT NULL OR prospect_id IS NOT NULL"
    )
    op.create_index("ix_enrichment_runs_prospect", "enrichment_runs", ["prospect_id", sa.text("created_at DESC")])


def downgrade() -> None:
    op.drop_index("ix_enrichment_runs_prospect", table_name="enrichment_runs")
    op.drop_constraint("ck_enrichment_runs_subject", "enrichment_runs", type_="check")
    op.execute("DELETE FROM enrichment_runs WHERE account_id IS NULL")
    op.alter_column("enrichment_runs", "account_id", nullable=False)
    op.drop_column("enrichment_runs", "prospect_id")
    op.execute("DROP TRIGGER IF EXISTS trg_contacts_audit ON contacts")
    op.execute("DROP TRIGGER IF EXISTS trg_contacts_version ON contacts")
    op.drop_column("contacts", "version")
