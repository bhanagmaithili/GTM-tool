"""How the CRM talks to Agent Studio now (spec section 29): a webhook per workflow, an agent ID per single-agent job, and results posted back.

A webhook answers with no run ID, so there's nothing to poll or resume. ``sourcing.review_loop`` goes, because each account's review
workflow and its gate only worked by answering a running execution. A reviewer's comment starts the re-research agent instead.

Revision ID: 195
Revises: 194
Create Date: 2026-10-31
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "195"
down_revision = "194"
branch_labels = None
depends_on = None

AGENT_SLOTS = ("sourcing.rework", "prospecting.fix", "reply_agent")
RUN_ISSUES_BEFORE = "The run finished, and reported these along the way:\n{issues}\nStudio execution: {execution_url}"
RUN_ISSUES_AFTER = "The run finished, and reported these along the way:\n{issues}\nRun: {run_id}"


def upgrade() -> None:
    op.add_column("studio_job_slots", sa.Column("webhook_sealed", sa.Text(), nullable=True))
    op.add_column("studio_job_slots", sa.Column("max_run_minutes", sa.Integer(), nullable=True))
    for column in (
        sa.Column("payload_hash", sa.String(64), nullable=True),
        sa.Column("output", JSONB(), nullable=True),
        sa.Column("output_hash", sa.String(64), nullable=True),
        sa.Column("usage", JSONB(), nullable=True),
        sa.Column("start_attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=True),
        sa.Column("entity_type", sa.String(24), nullable=True),
        sa.Column("entity_id", UUID(as_uuid=True), nullable=True),
    ):
        op.add_column("studio_run_log", column)
    op.drop_constraint("ck_studio_run_log_status", "studio_run_log", type_="check")
    op.create_check_constraint("ck_studio_run_log_status", "studio_run_log", "status IN ('queued', 'running', 'succeeded', 'failed', 'failed_to_start', 'no_result')")
    op.create_table(
        "studio_connection",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("token_sealed", sa.Text(), nullable=True),
        sa.Column("token_hash", sa.String(64), nullable=True),
        sa.Column("token_last4", sa.String(4), nullable=True),
        sa.Column("token_created_at", sa.DateTime(), nullable=True),
        sa.Column("token_created_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("agent_key_sealed", sa.Text(), nullable=True),
        sa.Column("agent_secret_sealed", sa.Text(), nullable=True),
        sa.Column("agent_user_id", sa.String(64), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.execute("UPDATE studio_job_slots SET kind = 'agent' WHERE key = 'outreach_drafter'")
    for key in AGENT_SLOTS:
        op.execute(f"INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('{key}', 'agent', NULL, true, '') ON CONFLICT (key) DO NOTHING")
    op.execute("DELETE FROM studio_job_slots WHERE key = 'sourcing.review_loop'")
    op.execute("UPDATE studio_gate_answers SET status = 'skipped' WHERE status = 'pending'")
    op.execute("UPDATE sourcing_accounts SET review_loop_state = 'none' WHERE review_loop_state IN ('pending', 'started')")
    connection = op.get_bind()
    connection.execute(sa.text("UPDATE notification_rules SET email_template = :after WHERE key = 'run_issues' AND email_template = :before"), {"after": RUN_ISSUES_AFTER, "before": RUN_ISSUES_BEFORE})


def downgrade() -> None:
    connection = op.get_bind()
    connection.execute(sa.text("UPDATE notification_rules SET email_template = :before WHERE key = 'run_issues' AND email_template = :after"), {"after": RUN_ISSUES_AFTER, "before": RUN_ISSUES_BEFORE})
    op.execute("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('sourcing.review_loop', 'workflow', NULL, true, '') ON CONFLICT (key) DO NOTHING")
    op.execute("DELETE FROM studio_job_slots WHERE key IN ('sourcing.rework', 'prospecting.fix', 'reply_agent')")
    op.execute("UPDATE studio_job_slots SET kind = 'workflow' WHERE key = 'outreach_drafter'")
    op.drop_table("studio_connection")
    op.execute("UPDATE studio_run_log SET status = 'failed' WHERE status IN ('failed_to_start', 'no_result')")
    op.drop_constraint("ck_studio_run_log_status", "studio_run_log", type_="check")
    op.create_check_constraint("ck_studio_run_log_status", "studio_run_log", "status IN ('queued', 'running', 'succeeded', 'failed')")
    for name in ("entity_id", "entity_type", "next_attempt_at", "start_attempts", "usage", "output_hash", "output", "payload_hash"):
        op.drop_column("studio_run_log", name)
    op.drop_column("studio_job_slots", "max_run_minutes")
    op.drop_column("studio_job_slots", "webhook_sealed")
