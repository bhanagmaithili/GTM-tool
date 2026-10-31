"""Reviewed campaigns on top of sequences (spec section 21): nothing goes without a rep's click.

Every sequence that exists today stays as it is, ``reviewed`` false, and the people in it finish under today's rules.
A draft holds the words and the approval for one step of one person; ``sequence_step_runs`` goes on saying where they are.
An enrollment can now wait for room in the rep's day, so a waiting one counts as their one open enrollment too.

Revision ID: 192
Revises: 191
Create Date: 2026-10-31
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "192"
down_revision = "191"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sequences", sa.Column("reviewed", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("sequence_steps", sa.Column("ai_draft", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("sequence_steps", sa.Column("goal", sa.Text(), nullable=True))
    op.add_column("enrollments", sa.Column("start_after", sa.DateTime(), nullable=True))
    op.execute("DROP INDEX IF EXISTS ix_enrollments_one_active_per_contact")
    op.execute("CREATE UNIQUE INDEX ix_enrollments_one_active_per_contact ON enrollments (contact_id) WHERE status IN ('active', 'paused', 'queued')")
    op.create_index("ix_enrollments_queued", "enrollments", ["sender_id", "enrolled_at"], postgresql_where=sa.text("status = 'queued'"))

    op.create_table(
        "outreach_draft",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("enrollment_id", UUID(as_uuid=True), sa.ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("run_id", UUID(as_uuid=True), sa.ForeignKey("sequence_step_runs.id", ondelete="SET NULL"), nullable=True),
        sa.Column("contact_id", UUID(as_uuid=True), sa.ForeignKey("contacts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("account_company_id", UUID(as_uuid=True), sa.ForeignKey("companies.id", ondelete="SET NULL"), nullable=True),
        sa.Column("step_index", sa.Integer(), nullable=True),
        sa.Column("channel", sa.String(20), nullable=False),
        sa.Column("thread", sa.String(8), nullable=True),
        sa.Column("subject", sa.Text(), nullable=True),
        sa.Column("body", sa.Text(), nullable=True),
        sa.Column("ps_line", sa.Text(), nullable=True),
        sa.Column("generated_body", sa.Text(), nullable=True),
        sa.Column("generated_at", sa.DateTime(), nullable=True),
        sa.Column("edited", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("edit_distance", sa.Integer(), nullable=True),
        sa.Column("inputs", JSONB(), nullable=True),
        sa.Column("status", sa.String(12), nullable=False, server_default="draft"),
        sa.Column("hold_reason", sa.Text(), nullable=True),
        sa.Column("opened_at", sa.DateTime(), nullable=True),
        sa.Column("approved_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("approved_at", sa.DateTime(), nullable=True),
        sa.Column("scheduled_for", sa.DateTime(), nullable=True),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.Column("send_via", sa.String(16), nullable=True),
        sa.Column("outreach_inbox_id", UUID(as_uuid=True), nullable=True),
        sa.Column("gmail_message_id", sa.String(998), nullable=True),
        sa.Column("gmail_thread_id", sa.String(255), nullable=True),
        sa.Column("heyreach_ref", sa.String(255), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("drafting_run_id", UUID(as_uuid=True), sa.ForeignKey("studio_run_log.id", ondelete="SET NULL"), nullable=True),
        sa.Column("needs_refresh", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("updated_with_signal", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("signal_id", UUID(as_uuid=True), sa.ForeignKey("intent_signal.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("channel IN ('email', 'linkedin_connect', 'linkedin_message', 'call_task', 'reply_email', 'reply_linkedin')", name="ck_outreach_draft_channel"),
        sa.CheckConstraint("status IN ('draft', 'approved', 'scheduled', 'sent', 'skipped', 'discarded', 'failed', 'held')", name="ck_outreach_draft_status"),
    )
    op.create_index("ix_outreach_draft_enrollment", "outreach_draft", ["enrollment_id"])
    op.create_index("ix_outreach_draft_contact", "outreach_draft", ["contact_id"])
    op.create_index("ix_outreach_draft_open", "outreach_draft", ["status"], postgresql_where=sa.text("status IN ('draft', 'approved', 'scheduled', 'held')"))
    op.create_index("uq_outreach_draft_one_open_per_run", "outreach_draft", ["run_id"], unique=True, postgresql_where=sa.text("run_id IS NOT NULL AND status IN ('draft', 'approved', 'scheduled', 'held')"))
    op.create_index("uq_outreach_draft_signal", "outreach_draft", ["enrollment_id", "signal_id"], unique=True, postgresql_where=sa.text("signal_id IS NOT NULL"))
    op.execute("INSERT INTO studio_job_slots (key, kind, studio_id, enabled, schedule) VALUES ('outreach_drafter', 'workflow', NULL, true, '') ON CONFLICT (key) DO NOTHING")


def downgrade() -> None:
    op.execute("DELETE FROM studio_job_slots WHERE key = 'outreach_drafter'")
    op.drop_table("outreach_draft")
    op.drop_index("ix_enrollments_queued", table_name="enrollments")
    op.execute("DELETE FROM enrollments WHERE status = 'queued'")
    op.execute("DROP INDEX IF EXISTS ix_enrollments_one_active_per_contact")
    op.execute("CREATE UNIQUE INDEX ix_enrollments_one_active_per_contact ON enrollments (contact_id) WHERE status IN ('active', 'paused')")
    op.drop_column("enrollments", "start_after")
    op.drop_column("sequence_steps", "goal")
    op.drop_column("sequence_steps", "ai_draft")
    op.drop_column("sequences", "reviewed")
