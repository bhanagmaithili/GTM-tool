"""The migration before go-live (spec section 31): its jobs, a journal that makes any batch undoable, the new contact fields, and intent silent mode.

Nothing here changes a record on its own. The jobs only run once an admin has confirmed the database snapshot on Settings → Migration.

Revision ID: 196
Revises: 195
Create Date: 2026-10-31
"""
import json
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "196"
down_revision = "195"
branch_labels = None
depends_on = None

JOBS = ("M0", "M1", "M2", "M3", "M4", "M5", "M6", "M7", "M8", "M9", "M10")
SUMMARY_EMAIL = """Where the migration stands.
{jobs}
Credits used: {credits}
{url}"""
PEOPLE = ["rakesh@beacon.li"]


def upgrade() -> None:
    op.add_column("notification_settings", sa.Column("intent_silent_mode", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("intent_alerts", sa.Column("silent", sa.Boolean(), nullable=False, server_default=sa.false()))
    for column in (
        sa.Column("merged_from", JSONB(), nullable=True),
        sa.Column("migration_batch_id", UUID(as_uuid=True), nullable=True),
        sa.Column("past_companies", JSONB(), nullable=True),
        sa.Column("source", sa.String(32), nullable=True),
        sa.Column("source_detail", sa.Text(), nullable=True),
        sa.Column("cooldown_until", sa.Date(), nullable=True),
        sa.Column("last_touched_at", sa.DateTime(), nullable=True),
        sa.Column("touch_count", sa.Integer(), nullable=True),
        sa.Column("last_channel", sa.String(16), nullable=True),
        sa.Column("history_outcome", sa.String(20), nullable=True),
    ):
        op.add_column("contacts", column)
    op.add_column("companies", sa.Column("migration_batch_id", UUID(as_uuid=True), nullable=True))
    op.add_column("activities", sa.Column("migration_batch_id", UUID(as_uuid=True), nullable=True))
    op.create_table(
        "migration_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("snapshot_confirmed_at", sa.DateTime(), nullable=True),
        sa.Column("snapshot_confirmed_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("snapshot_note", sa.Text(), nullable=True),
        sa.Column("studio_started_at", sa.DateTime(), nullable=True),
        sa.Column("studio_started_by", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("merge_stop_percent", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("merge_stop_group", sa.Integer(), nullable=False, server_default="25"),
        sa.Column("drafts_per_rep_per_day", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("budgets", JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
    )
    op.execute("INSERT INTO migration_settings (id) VALUES (1)")
    op.create_table(
        "migration_job",
        sa.Column("key", sa.String(4), primary_key=True),
        sa.Column("status", sa.String(16), nullable=False, server_default="not_started"),
        sa.Column("counts", JSONB(), nullable=False, server_default="{}"),
        sa.Column("report", JSONB(), nullable=False, server_default="{}"),
        sa.Column("credits", JSONB(), nullable=False, server_default="{}"),
        sa.Column("cursor", JSONB(), nullable=False, server_default="{}"),
        sa.Column("stop_reason", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=True),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('not_started', 'dry_run_done', 'running', 'paused_budget', 'stopped', 'done')", name="ck_migration_job_status"),
    )
    for key in JOBS:
        op.execute(f"INSERT INTO migration_job (key) VALUES ('{key}')")
    op.create_table(
        "migration_batch",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("job_key", sa.String(4), sa.ForeignKey("migration_job.key"), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("counts", JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("undone_at", sa.DateTime(), nullable=True),
        sa.Column("undone_by_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
    )
    op.create_table(
        "migration_change",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("batch_id", UUID(as_uuid=True), sa.ForeignKey("migration_batch.id", ondelete="CASCADE"), nullable=False),
        sa.Column("table_name", sa.String(64), nullable=False),
        sa.Column("action", sa.String(8), nullable=False),
        sa.Column("pk", JSONB(), nullable=False),
        sa.Column("before", JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_migration_change_batch", "migration_change", ["batch_id", "id"])
    op.create_table(
        "migration_unmatched_row",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("batch_id", UUID(as_uuid=True), sa.ForeignKey("migration_batch.id", ondelete="SET NULL"), nullable=True),
        sa.Column("rep_id", UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("file_name", sa.Text(), nullable=True),
        sa.Column("tab", sa.Text(), nullable=True),
        sa.Column("row_number", sa.Integer(), nullable=True),
        sa.Column("data", JSONB(), nullable=False, server_default="{}"),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False, server_default="open"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )
    connection = op.get_bind()
    for key, name, at in (("migration_summary_am", "Migration summary, morning", "08:00"), ("migration_summary_pm", "Migration summary, evening", "20:00")):
        connection.execute(
            sa.text(
                "INSERT INTO notification_rules (id, key, name, event, position, send_email, recipients, schedule, dedupe_hours, email_subject, email_template) "
                "VALUES (:id, :key, :name, 'migration.summary', 160, true, CAST(:recipients AS jsonb), CAST(:schedule AS jsonb), 0, 'Migration summary', :template)"
            ),
            {"id": uuid.uuid4(), "key": key, "name": name, "recipients": json.dumps({"emails": PEOPLE}), "schedule": json.dumps({"time": at, "timezone": "America/Los_Angeles"}), "template": SUMMARY_EMAIL},
        )


def downgrade() -> None:
    op.execute("DELETE FROM notification_sends WHERE rule_id IN (SELECT id FROM notification_rules WHERE key IN ('migration_summary_am', 'migration_summary_pm'))")
    op.execute("DELETE FROM notification_rules WHERE key IN ('migration_summary_am', 'migration_summary_pm')")
    op.drop_table("migration_unmatched_row")
    op.drop_table("migration_change")
    op.drop_table("migration_batch")
    op.drop_table("migration_job")
    op.drop_table("migration_settings")
    op.drop_column("activities", "migration_batch_id")
    op.drop_column("companies", "migration_batch_id")
    for name in ("history_outcome", "last_channel", "touch_count", "last_touched_at", "cooldown_until", "source_detail", "source", "past_companies", "migration_batch_id", "merged_from"):
        op.drop_column("contacts", name)
    op.drop_column("intent_alerts", "silent")
    op.drop_column("notification_settings", "intent_silent_mode")
