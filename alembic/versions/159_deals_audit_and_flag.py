"""Deals: row audit history, and the pilot flag for the rebuilt pipeline.

Every change to a deal, from either app, lands in ``audit_log`` with who made
it, so the rebuilt deal page can show its history. Columns that jobs rewrite on
a schedule (health, stage age, last activity, AI task bookkeeping) stay out.

Revision ID: 159
Revises: 158
Create Date: 2026-10-27
"""
from alembic import op

revision = "159"
down_revision = "158"
branch_labels = None
depends_on = None

AUDIT_IGNORED = (
    "updated_at",
    "days_in_stage",
    "stage_entered_at",
    "last_activity_at",
    "health",
    "health_score",
    "stakeholder_count",
    "next_step_updated_at",
    "owner_id",
    "ai_tasks_refreshed_at",
    "ai_tasks_input_hash",
    "ai_tasks_refresh_requested_at",
)


def upgrade() -> None:
    ignored = ", ".join(f"'{column}'" for column in AUDIT_IGNORED)
    op.execute(
        "CREATE TRIGGER trg_deals_audit AFTER INSERT OR UPDATE OR DELETE ON deals "
        f"FOR EACH ROW EXECUTE FUNCTION gtm_audit_row({ignored})"
    )
    op.execute(
        """
        INSERT INTO feature_flags (key, description)
        VALUES ('deals_v2', 'Rebuilt Pipeline: board, table, deal record and MEDDPICC (pilot).')
        ON CONFLICT (key) DO NOTHING;
        """
    )


def downgrade() -> None:
    op.execute("DELETE FROM feature_flags WHERE key = 'deals_v2'")
    op.execute("DROP TRIGGER IF EXISTS trg_deals_audit ON deals")
