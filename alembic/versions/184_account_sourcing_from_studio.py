"""Account sourcing from Agent Studio: the research queues, the runs that fill them and the settings they run on.

Accounts Studio researches wait in ``sourcing_accounts``, one row per domain per section (test runs keep their own rows,
so a test can never block a real account). ``sourcing_others`` remembers what a run ruled out, so it isn't researched
again. ``studio_run_log`` is every Studio run; ``scheduled_for`` is unique, so a schedule can't fire twice, and a motion has one real and one test run going at most.
``studio_job_slots`` holds the Studio IDs, so swapping an agent is a settings change. Scheduled runs start switched off.

Deals gain ``do_not_target``, ``do_not_target_reason`` and ``revisit_date``, which decide when a company may be researched again.

Revision ID: 184
Revises: 183
Create Date: 2026-10-30
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "184"
down_revision = "183"
branch_labels = None
depends_on = None

SLOTS = [
    ("sourcing.research", "workflow", "6ae4de1829c58bb191244238", "09:00 on working days per motion, and Find new accounts"),
    ("sourcing.review_loop", "workflow", "6ae4ddfda91ef97ce6cbbb2f", "Per researched account"),
    ("intent.tracking", "workflow", "6ae4e694ad6068e510e41545", "Watchlist events and the daily scan"),
    ("intent.agent_direct", "agent", "6ae4e67b4a4c3b2d7ffa896a", "Optional Check intent now"),
    ("partner.research", "workflow", None, "M3 daily run"),
]
MOTION = {"target_qualified": 20, "max_researched": 60, "max_rounds": 6, "run_time": "09:00", "timezone": "America/Los_Angeles", "sources": [], "enabled": False}
WINDOWS = {"not_a_fit": 6, "review_later": 3, "churned": 12, "cold": 3, "closed_lost": 6, "on_hold": 3, "backlog_floor": 200}


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def upgrade() -> None:
    op.create_table(
        "sourcing_accounts",
        _uuid("id", primary_key=True),
        sa.Column("section", sa.String(16), nullable=False),
        sa.Column("motion", sa.String(4), nullable=False),
        sa.Column("domain", sa.String(), nullable=False),
        sa.Column("company_name", sa.String(), nullable=False),
        _uuid("company_id", sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, server_default="pending_review"),
        sa.Column("research", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("research_history", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("source_id", sa.String(), nullable=True),
        sa.Column("channel", sa.String(), nullable=True),
        sa.Column("exa_fallback", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("verdict", sa.String(), nullable=True),
        sa.Column("tier", sa.String(), nullable=True),
        sa.Column("icp_fit", sa.Integer(), nullable=True),
        sa.Column("intent", sa.Integer(), nullable=True),
        sa.Column("confidence", sa.String(), nullable=True),
        sa.Column("lead_package", sa.String(), nullable=True),
        sa.Column("past_context", postgresql.JSONB(), nullable=True),
        sa.Column("ignore_reason", sa.String(), nullable=True),
        sa.Column("review_after", sa.Date(), nullable=True),
        sa.Column("run_id", sa.String(), nullable=True),
        _uuid("reviewed_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        _uuid("assigned_ae_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("assigned_at", sa.DateTime(), nullable=True),
        sa.Column("possible_duplicate", sa.Boolean(), nullable=False, server_default=sa.false()),
        _uuid("duplicate_of_id", sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("duplicate_of_name", sa.String(), nullable=True),
        sa.Column("routing_notes", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("section IN ('sales', 'partner')", name="ck_sourcing_accounts_section"),
        sa.CheckConstraint("motion IN ('M1', 'M2', 'M3', 'M4')", name="ck_sourcing_accounts_motion"),
        sa.CheckConstraint(
            "status IN ('researching', 'pending_review', 'approved', 'ignored', 'rework_requested', 'resubmitted', 'backlog', 'assigned', 'snoozed', 'dismissed')",
            name="ck_sourcing_accounts_status",
        ),
    )
    op.create_index("uq_sourcing_accounts_section_domain", "sourcing_accounts", ["section", "domain"], unique=True, postgresql_where=sa.text("NOT is_test"))
    op.create_index("uq_sourcing_accounts_test_run", "sourcing_accounts", ["section", "domain", "run_id"], unique=True, postgresql_where=sa.text("is_test"))
    op.create_index("ix_sourcing_accounts_queue", "sourcing_accounts", ["section", "motion", "status"])

    op.create_table(
        "sourcing_others",
        sa.Column("domain", sa.String(), primary_key=True),
        sa.Column("company_name", sa.String(), nullable=False, server_default=""),
        sa.Column("verdict", sa.String(), nullable=True),
        sa.Column("motion", sa.String(), nullable=True),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("run_id", sa.String(), nullable=True),
        sa.Column("research", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    op.create_table(
        "studio_run_log",
        _uuid("id", primary_key=True),
        sa.Column("job_slot", sa.String(48), nullable=False),
        sa.Column("workflow_id", sa.String(), nullable=True),
        sa.Column("execution_id", sa.String(), nullable=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="queued"),
        sa.Column("section", sa.String(16), nullable=True),
        sa.Column("motion", sa.String(4), nullable=True),
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("target_qualified", sa.Integer(), nullable=True),
        sa.Column("max_researched", sa.Integer(), nullable=True),
        sa.Column("max_rounds", sa.Integer(), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(), nullable=True),
        _uuid("started_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("queued_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("ended_at", sa.DateTime(), nullable=True),
        sa.Column("ingested_at", sa.DateTime(), nullable=True),
        sa.Column("counts", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("tokens_or_credits", postgresql.JSONB(), nullable=True),
        sa.Column("health", postgresql.JSONB(), nullable=True),
        sa.Column("skipped", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("error", sa.Text(), nullable=True),
        sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="ck_studio_run_log_status"),
    )
    op.create_index("ix_studio_run_log_status", "studio_run_log", ["status"])
    op.create_index("ix_studio_run_log_queued_at", "studio_run_log", ["queued_at"])
    op.create_index("ix_studio_run_log_execution_id", "studio_run_log", ["execution_id"])
    op.create_index("uq_studio_run_log_schedule", "studio_run_log", ["motion", "scheduled_for"], unique=True, postgresql_where=sa.text("scheduled_for IS NOT NULL"))
    op.create_index("uq_studio_run_log_active", "studio_run_log", ["motion", "is_test"], unique=True, postgresql_where=sa.text("status IN ('queued', 'running')"))

    slots = op.create_table(
        "studio_job_slots",
        sa.Column("key", sa.String(48), primary_key=True),
        sa.Column("kind", sa.String(16), nullable=False, server_default="workflow"),
        sa.Column("studio_id", sa.String(), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("schedule", sa.String(), nullable=False, server_default=""),
        _uuid("updated_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind IN ('workflow', 'agent')", name="ck_studio_job_slots_kind"),
    )
    op.bulk_insert(slots, [{"key": key, "kind": kind, "studio_id": studio_id, "schedule": schedule} for key, kind, studio_id, schedule in SLOTS])

    settings = op.create_table(
        "sourcing_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("motions", postgresql.JSONB(), nullable=False),
        sa.Column("windows", postgresql.JSONB(), nullable=False),
        _uuid("updated_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.bulk_insert(settings, [{"id": 1, "motions": {motion: dict(MOTION) for motion in ("M1", "M2", "M3", "M4")}, "windows": WINDOWS}])

    op.add_column("deals", sa.Column("do_not_target", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("deals", sa.Column("do_not_target_reason", sa.Text(), nullable=True))
    op.add_column("deals", sa.Column("revisit_date", sa.Date(), nullable=True))


def downgrade() -> None:
    op.drop_column("deals", "revisit_date")
    op.drop_column("deals", "do_not_target_reason")
    op.drop_column("deals", "do_not_target")
    op.drop_table("sourcing_settings")
    op.drop_table("studio_job_slots")
    op.drop_table("studio_run_log")
    op.drop_table("sourcing_others")
    op.drop_table("sourcing_accounts")
