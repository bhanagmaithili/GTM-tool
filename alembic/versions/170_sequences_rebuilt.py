"""Sequences, rebuilt (owner approved 2026-10-28): versions, step runs, sending from the rep's own Gmail.

- sequences gain a description, a status (draft, active, paused, archived), their own settings (sending hours, who
  a reply stops) and pointers to the published version and the draft being edited.
- sequence_versions: publishing freezes the steps; people already enrolled stay on the version they started.
- sequence_steps belong to a version and carry their content: the wait (amount and unit), how an email goes (sent
  automatically, or reviewed first), subject and body with merge fields, replying in the same thread, Zippy's
  instructions, a task's title and notes, an "only if" condition and a second version to test. New kinds: WhatsApp,
  a custom task, and a hand-off to an Instantly campaign.
- enrollments gain the version, who sends (sender_id), pause and stop details, the Gmail thread their emails share,
  a group for enrolling a whole account, the prospect's time zone and the tone of their reply. A paused enrollment
  still counts as the person's one sequence.
- sequence_step_runs: one row per step a person reaches; what happened, and what's next.
- sequence_settings: the workspace's sending rules (daily cap per mailbox, sending hours, holidays, gaps, bounces).

Existing sequences become version 1. Their steps move onto it unchanged, except that personal email steps become
"review before sending" and Instantly email steps become Instantly hand-offs. Each enrollment's step tasks become runs.

Revision ID: 170
Revises: 169
Create Date: 2026-10-28
"""
import json
import math
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "170"
down_revision = "169"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)
JSONB = postgresql.JSONB()


def upgrade() -> None:
    op.add_column("sequences", sa.Column("description", sa.Text()))
    op.add_column("sequences", sa.Column("status", sa.String(16), nullable=False, server_default="active"))
    op.add_column("sequences", sa.Column("settings", JSONB, nullable=False, server_default="{}"))
    op.add_column("sequences", sa.Column("current_version_id", UUID))
    op.add_column("sequences", sa.Column("draft_version_id", UUID))
    op.add_column("sequences", sa.Column("archived_at", sa.DateTime()))

    op.create_table(
        "sequence_versions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("sequence_id", UUID, sa.ForeignKey("sequences.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text()),
        sa.Column("created_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("published_at", sa.DateTime()),
        sa.UniqueConstraint("sequence_id", "number", name="uq_sequence_versions_number"),
    )

    op.add_column("sequence_steps", sa.Column("version_id", UUID, sa.ForeignKey("sequence_versions.id", ondelete="CASCADE"), index=True))
    op.add_column("sequence_steps", sa.Column("wait_amount", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("sequence_steps", sa.Column("wait_unit", sa.String(16), nullable=False, server_default="business_days"))
    op.add_column("sequence_steps", sa.Column("email_mode", sa.String(16)))
    op.add_column("sequence_steps", sa.Column("subject", sa.Text()))
    op.add_column("sequence_steps", sa.Column("body", sa.Text()))
    op.add_column("sequence_steps", sa.Column("thread_reply", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("sequence_steps", sa.Column("ai_instructions", sa.Text()))
    op.add_column("sequence_steps", sa.Column("title", sa.Text()))
    op.add_column("sequence_steps", sa.Column("notes", sa.Text()))
    op.add_column("sequence_steps", sa.Column("condition", sa.String(32)))
    op.add_column("sequence_steps", sa.Column("variant_b", JSONB))

    op.add_column("enrollments", sa.Column("version_id", UUID, sa.ForeignKey("sequence_versions.id", ondelete="SET NULL")))
    op.add_column("enrollments", sa.Column("sender_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL"), index=True))
    op.add_column("enrollments", sa.Column("paused_until", sa.DateTime()))
    op.add_column("enrollments", sa.Column("pause_reason", sa.Text()))
    op.add_column("enrollments", sa.Column("stop_reason", sa.String(40)))
    op.add_column("enrollments", sa.Column("stopped_at", sa.DateTime()))
    op.add_column("enrollments", sa.Column("gmail_thread_id", sa.String(255)))
    op.add_column("enrollments", sa.Column("last_message_id", sa.String(998)))
    op.add_column("enrollments", sa.Column("thread_subject", sa.Text()))
    op.add_column("enrollments", sa.Column("group_id", UUID, index=True))
    op.add_column("enrollments", sa.Column("timezone", sa.String(64)))
    op.add_column("enrollments", sa.Column("replied_at", sa.DateTime()))
    op.add_column("enrollments", sa.Column("reply_tone", sa.String(16)))
    op.add_column("enrollments", sa.Column("instantly_cleanup", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("DROP INDEX IF EXISTS ix_enrollments_one_active_per_contact")
    op.execute(
        "CREATE UNIQUE INDEX ix_enrollments_one_active_per_contact ON enrollments (contact_id) "
        "WHERE status IN ('active', 'paused')"
    )

    op.create_table(
        "sequence_step_runs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("enrollment_id", UUID, sa.ForeignKey("enrollments.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("step_id", UUID, sa.ForeignKey("sequence_steps.id", ondelete="SET NULL")),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("due_at", sa.DateTime()),
        sa.Column("claimed_at", sa.DateTime()),
        sa.Column("done_at", sa.DateTime()),
        sa.Column("task_id", UUID, sa.ForeignKey("tasks.id", ondelete="SET NULL"), index=True),
        sa.Column("activity_id", UUID),
        sa.Column("subject", sa.Text()),
        sa.Column("body", sa.Text()),
        sa.Column("variant", sa.String(1)),
        sa.Column("drafted_by_ai", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("message_id", sa.String(998), index=True),
        sa.Column("gmail_thread_id", sa.String(255)),
        sa.Column("sender_email", sa.String(320)),
        sa.Column("attention", sa.Text()),
        sa.Column("error", sa.Text()),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("outcome", sa.String(40)),
        sa.Column("bounced_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("enrollment_id", "step_id", name="uq_sequence_step_runs_step"),
    )
    op.create_index("ix_sequence_step_runs_due", "sequence_step_runs", ["status", "due_at"])

    op.create_table(
        "sequence_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("settings", JSONB, nullable=False, server_default="{}"),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )

    _carry_over(op.get_bind())


def _wait(minutes: int) -> tuple[int, str]:
    minutes = max(0, int(minutes or 0))
    if minutes % 1440 == 0:
        return minutes // 1440, "days"
    return math.ceil(minutes / 60), "hours"


def _carry_over(bind) -> None:
    """Each sequence's steps become its version 1; enrollments and their step tasks follow."""
    sequences = bind.execute(sa.text("SELECT id, owner_id, created_at FROM sequences")).all()
    for sequence_id, owner_id, created_at in sequences:
        version_id = uuid.uuid4()
        bind.execute(sa.text(
            "INSERT INTO sequence_versions (id, sequence_id, number, status, created_by_id, created_at, published_at) "
            "VALUES (:id, :s, 1, 'published', :o, :c, :c)"
        ), {"id": version_id, "s": sequence_id, "o": owner_id, "c": created_at})  # fmt: skip
        bind.execute(sa.text("UPDATE sequences SET current_version_id = :v WHERE id = :s"), {"v": version_id, "s": sequence_id})
        steps = bind.execute(sa.text("SELECT id, type, send_via, delay_minutes FROM sequence_steps WHERE sequence_id = :s"), {"s": sequence_id}).all()
        for step_id, kind, send_via, delay in steps:
            amount, unit = _wait(delay)
            kind, mode = ("instantly", None) if kind == "email" and send_via == "instantly" else (kind, "review" if kind == "email" else None)
            bind.execute(sa.text(
                "UPDATE sequence_steps SET version_id = :v, wait_amount = :a, wait_unit = :u, type = :k, email_mode = :m WHERE id = :id"
            ), {"v": version_id, "a": amount, "u": unit, "k": kind, "m": mode, "id": step_id})  # fmt: skip
    bind.execute(sa.text(
        "UPDATE enrollments e SET version_id = s.current_version_id, sender_id = e.enrolled_by FROM sequences s WHERE s.id = e.sequence_id"
    ))  # fmt: skip
    bind.execute(sa.text("UPDATE enrollments SET stop_reason = 'removed' WHERE status = 'removed' AND stop_reason IS NULL"))
    # Every step task an enrollment ever had becomes a run: done, dismissed (skipped) or still waiting.
    bind.execute(sa.text("""
        INSERT INTO sequence_step_runs (id, enrollment_id, step_id, step_number, kind, status, due_at, done_at, task_id, created_at, updated_at)
        SELECT gen_random_uuid(), t.enrollment_id, t.step_id,
               COALESCE((SELECT COUNT(*) FROM sequence_steps o JOIN sequence_steps me ON me.id = t.step_id
                         WHERE o.version_id = me.version_id AND o."order" <= me."order"), 1),
               COALESCE(st.type, 'task'),
               CASE WHEN t.status IN ('completed', 'done') THEN 'done' WHEN t.status = 'open' THEN 'waiting' ELSE 'skipped' END,
               t.due_at, t.completed_at, t.id, t.created_at, now()
        FROM tasks t LEFT JOIN sequence_steps st ON st.id = t.step_id
        WHERE t.source = 'cadence' AND t.enrollment_id IS NOT NULL AND t.step_id IS NOT NULL
        ON CONFLICT ON CONSTRAINT uq_sequence_step_runs_step DO NOTHING
    """))
    bind.execute(sa.text("INSERT INTO sequence_settings (id, settings) VALUES (1, CAST(:s AS jsonb)) ON CONFLICT (id) DO NOTHING"),
                 {"s": json.dumps({})})


def downgrade() -> None:
    op.drop_table("sequence_settings")
    op.drop_index("ix_sequence_step_runs_due", table_name="sequence_step_runs")
    op.drop_table("sequence_step_runs")
    op.execute("DROP INDEX IF EXISTS ix_enrollments_one_active_per_contact")
    op.execute("CREATE UNIQUE INDEX ix_enrollments_one_active_per_contact ON enrollments (contact_id) WHERE status = 'active'")
    for column in ("instantly_cleanup", "reply_tone", "replied_at", "timezone", "group_id", "thread_subject", "last_message_id",
                   "gmail_thread_id", "stopped_at", "stop_reason", "pause_reason", "paused_until", "sender_id", "version_id"):
        op.drop_column("enrollments", column)
    for column in ("variant_b", "condition", "notes", "title", "ai_instructions", "thread_reply", "body", "subject", "email_mode",
                   "wait_unit", "wait_amount", "version_id"):
        op.drop_column("sequence_steps", column)
    op.drop_table("sequence_versions")
    for column in ("archived_at", "draft_version_id", "current_version_id", "settings", "status", "description"):
        op.drop_column("sequences", column)
