"""Intent tracking: who's on the watchlist, what was found, and the alerts that came of it.

``intent_watch`` holds one row per company domain being watched, kept in step with deals and the Account Backlog by the
minute tick. ``intent_signal`` and ``intent_score_history`` are what checks found; ``intent_alerts`` are the high-intent
triggers that need a person. Deals gain their current score, the High intent flag and the MQL gate's answer. Studio runs
keep what they were asked (``request``) and every account's full result (``results``).

Intent tracking starts switched off, as scheduled research does.

Revision ID: 186
Revises: 185
Create Date: 2026-10-30
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "186"
down_revision = "185"
branch_labels = None
depends_on = None

INTENT = '{"enabled": false, "run_time": "04:00", "timezone": "America/Los_Angeles", "nightly_cap": 60, "min_gap_active": 3, "min_gap_other": 7, "hot_every_days": 7, "warm_every_days": 30, "active_weekdays": [0, 3], "batch_items": 25, "batch_size": 2}'


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def upgrade() -> None:
    op.add_column("deals", sa.Column("high_intent", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("deals", sa.Column("high_intent_payload", postgresql.JSONB(), nullable=True))
    op.add_column("deals", sa.Column("intent_score", sa.Integer(), nullable=True))
    op.add_column("deals", sa.Column("intent_trend", sa.String(), nullable=True))
    op.add_column("deals", sa.Column("motion_fit", sa.String(8), nullable=True))
    op.add_column("deals", sa.Column("mql_qualified_at", sa.DateTime(), nullable=True))
    op.add_column("deals", sa.Column("mql_reason", sa.Text(), nullable=True))
    op.create_index("ix_deals_high_intent", "deals", ["high_intent"], postgresql_where=sa.text("high_intent"))

    op.add_column("studio_run_log", sa.Column("request", postgresql.JSONB(), nullable=True))
    op.add_column("studio_run_log", sa.Column("results", postgresql.JSONB(), nullable=True))
    op.add_column("sourcing_settings", sa.Column("intent", postgresql.JSONB(), nullable=False, server_default=INTENT))

    op.create_table(
        "intent_watch",
        _uuid("id", primary_key=True),
        sa.Column("domain", sa.String(), nullable=False),
        sa.Column("company_name", sa.String(), nullable=False, server_default=""),
        _uuid("company_id", sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        _uuid("deal_id", sa.ForeignKey("deals.id", ondelete="SET NULL"), nullable=True),
        _uuid("sourcing_account_id", sa.ForeignKey("sourcing_accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("segment", sa.String(16), nullable=False),
        sa.Column("stage", sa.String(), nullable=True),
        sa.Column("trigger_reason", sa.String(), nullable=True),
        sa.Column("triggered_at", sa.DateTime(), nullable=True),
        sa.Column("last_checked_at", sa.DateTime(), nullable=True),
        sa.Column("last_score", sa.Integer(), nullable=True),
        _uuid("queued_run_id", sa.ForeignKey("studio_run_log.id", ondelete="SET NULL"), nullable=True),
        sa.Column("sweep_state", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("last_swept_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("segment IN ('active', 'hot', 'warm', 'longtail', 'client')", name="ck_intent_watch_segment"),
        sa.UniqueConstraint("domain", name="uq_intent_watch_domain"),
    )
    op.create_index("ix_intent_watch_deal", "intent_watch", ["deal_id"])
    op.create_index("ix_intent_watch_company", "intent_watch", ["company_id"])
    op.create_index("ix_intent_watch_segment", "intent_watch", ["segment"])

    op.create_table(
        "intent_signal",
        _uuid("id", primary_key=True),
        sa.Column("domain", sa.String(), nullable=False),
        _uuid("deal_id", sa.ForeignKey("deals.id", ondelete="SET NULL"), nullable=True),
        _uuid("sourcing_account_id", sa.ForeignKey("sourcing_accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("source", sa.String(32), nullable=False, server_default="intent_agent"),
        sa.Column("polarity", sa.String(8), nullable=False, server_default="positive"),
        sa.Column("type", sa.String(), nullable=True),
        sa.Column("detail", sa.Text(), nullable=True),
        sa.Column("date", sa.String(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("strength", sa.String(8), nullable=True),
        sa.Column("is_trigger", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("execution_id", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_intent_signal_domain_created", "intent_signal", ["domain", "created_at"])
    op.create_table(
        "intent_score_history",
        _uuid("id", primary_key=True),
        sa.Column("domain", sa.String(), nullable=False),
        sa.Column("score", sa.Integer(), nullable=True),
        sa.Column("trend", sa.String(), nullable=True),
        sa.Column("checked_at", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("domain", "checked_at", name="uq_intent_score_history_domain_checked_at"),
    )
    op.create_table(
        "intent_alerts",
        _uuid("id", primary_key=True),
        sa.Column("idempotency_key", sa.String(), nullable=False),
        sa.Column("domain", sa.String(), nullable=False),
        _uuid("deal_id", sa.ForeignKey("deals.id", ondelete="SET NULL"), nullable=True),
        _uuid("sourcing_account_id", sa.ForeignKey("sourcing_accounts.id", ondelete="SET NULL"), nullable=True),
        sa.Column("kind", sa.String(24), nullable=True),
        sa.Column("title", sa.Text(), nullable=False, server_default=""),
        sa.Column("notify", sa.String(16), nullable=True),
        sa.Column("intent_score", sa.Integer(), nullable=True),
        sa.Column("trend", sa.String(), nullable=True),
        sa.Column("triggers", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(8), nullable=False, server_default="open"),
        sa.Column("snoozed_until", sa.Date(), nullable=True),
        _uuid("resolved_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(), nullable=True),
        sa.Column("resolved_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_intent_alerts_status"),
        sa.UniqueConstraint("idempotency_key", name="uq_intent_alerts_idempotency_key"),
    )
    op.create_index("ix_intent_alerts_deal_status", "intent_alerts", ["deal_id", "status"])
    op.create_index("ix_intent_alerts_status_created", "intent_alerts", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("intent_alerts")
    op.drop_table("intent_score_history")
    op.drop_table("intent_signal")
    op.drop_table("intent_watch")
    op.drop_column("sourcing_settings", "intent")
    op.drop_column("studio_run_log", "results")
    op.drop_column("studio_run_log", "request")
    op.drop_index("ix_deals_high_intent", table_name="deals")
    for column in ("mql_reason", "mql_qualified_at", "motion_fit", "intent_trend", "intent_score", "high_intent_payload", "high_intent"):
        op.drop_column("deals", column)
