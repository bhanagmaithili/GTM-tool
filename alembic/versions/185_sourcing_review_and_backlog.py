"""Reviewing researched accounts and working the Account Backlog.

``review_comments`` is each account's thread, typed or spoken; spoken ones keep their audio in
``sourcing_comment_audio``, in Postgres as deal documents do, because the API and worker pods share no disk.
``studio_gate_answers`` holds what a reviewer decided until Studio has taken it, so a decision never waits on Studio.

The app used to put Backlog back in any stored stage list that lacked it. It no longer does, so the stage can be
retired once its deals move to the Account Backlog. Any stored list lacking it gets it here, so no lane disappears.

Revision ID: 185
Revises: 184
Create Date: 2026-10-30
"""
import json

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "185"
down_revision = "184"
branch_labels = None
depends_on = None

BACKLOG = {"id": "backlog", "label": "BACKLOG", "group": "closed", "color": "#f97316"}


def _uuid(name: str, *args, **kwargs) -> sa.Column:
    return sa.Column(name, postgresql.UUID(as_uuid=True), *args, **kwargs)


def _keep_backlog_lane() -> None:
    bind = op.get_bind()
    stored = bind.execute(sa.text("SELECT deal_stage_settings FROM workspace_settings WHERE id = 1")).scalar()
    stages = json.loads(stored) if isinstance(stored, str) else stored
    if not isinstance(stages, list) or not stages or any(isinstance(s, dict) and s.get("id") == "backlog" for s in stages):
        return
    ids = [s.get("id") if isinstance(s, dict) else None for s in stages]
    at = ids.index("closed_won") + 1 if "closed_won" in ids else ids.index("churned") if "churned" in ids else len(stages)
    stages.insert(at, BACKLOG)
    bind.execute(sa.text("UPDATE workspace_settings SET deal_stage_settings = CAST(:stages AS json) WHERE id = 1"), {"stages": json.dumps(stages)})


def upgrade() -> None:
    op.add_column("sourcing_accounts", sa.Column("review_execution_id", sa.String(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("review_loop_state", sa.String(16), nullable=False, server_default="none"))
    op.add_column("sourcing_accounts", sa.Column("review_loop_error", sa.Text(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("review_round", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("sourcing_accounts", sa.Column("last_resubmit_key", sa.String(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("high_intent", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("sourcing_accounts", sa.Column("high_intent_payload", postgresql.JSONB(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("intent_trend", sa.String(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("snoozed_until", sa.Date(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("dismissed_reason", sa.Text(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("backlog_at", sa.DateTime(), nullable=True))
    op.add_column("sourcing_accounts", sa.Column("assign_synced_at", sa.DateTime(), nullable=True))
    op.create_check_constraint("ck_sourcing_accounts_review_loop_state", "sourcing_accounts", "review_loop_state IN ('none', 'pending', 'started', 'failed')")
    op.create_index("ix_sourcing_accounts_review_execution_id", "sourcing_accounts", ["review_execution_id"])
    # What's already waiting for review gets its review loop, as new arrivals do.
    op.execute("UPDATE sourcing_accounts SET review_loop_state = 'pending' WHERE NOT is_test AND status IN ('pending_review', 'rework_requested', 'resubmitted')")

    op.create_table(
        "sourcing_comment_audio",
        _uuid("id", primary_key=True),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("data", sa.LargeBinary(), nullable=False),
        _uuid("uploaded_by_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "review_comments",
        _uuid("id", primary_key=True),
        _uuid("sourcing_account_id", sa.ForeignKey("sourcing_accounts.id", ondelete="CASCADE"), nullable=False),
        _uuid("author_id", sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("type", sa.String(8), nullable=False),
        sa.Column("purpose", sa.String(8), nullable=False, server_default="comment"),
        sa.Column("text", sa.Text(), nullable=True),
        _uuid("audio_id", sa.ForeignKey("sourcing_comment_audio.id", ondelete="SET NULL"), nullable=True),
        sa.Column("transcript_status", sa.String(8), nullable=False, server_default="none"),
        sa.Column("transcript_error", sa.Text(), nullable=True),
        sa.Column("round", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("type IN ('text', 'voice')", name="ck_review_comments_type"),
        sa.CheckConstraint("purpose IN ('comment', 'note')", name="ck_review_comments_purpose"),
        sa.CheckConstraint("transcript_status IN ('none', 'pending', 'done', 'failed')", name="ck_review_comments_transcript_status"),
    )
    op.create_index("ix_review_comments_account", "review_comments", ["sourcing_account_id", "created_at"])
    op.create_index("ix_review_comments_audio", "review_comments", ["audio_id"])
    op.create_table(
        "studio_gate_answers",
        _uuid("id", primary_key=True),
        _uuid("sourcing_account_id", sa.ForeignKey("sourcing_accounts.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event", sa.String(32), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("status", sa.String(8), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(), nullable=True),
        sa.CheckConstraint("status IN ('pending', 'sent', 'failed', 'skipped')", name="ck_studio_gate_answers_status"),
    )
    op.create_index("ix_studio_gate_answers_due", "studio_gate_answers", ["next_attempt_at"], postgresql_where=sa.text("status = 'pending'"))
    op.create_index("ix_studio_gate_answers_account", "studio_gate_answers", ["sourcing_account_id", "created_at"])
    _keep_backlog_lane()


def downgrade() -> None:
    op.drop_table("studio_gate_answers")
    op.drop_table("review_comments")
    op.drop_table("sourcing_comment_audio")
    op.drop_index("ix_sourcing_accounts_review_execution_id", table_name="sourcing_accounts")
    op.drop_constraint("ck_sourcing_accounts_review_loop_state", "sourcing_accounts", type_="check")
    for column in (
        "assign_synced_at", "backlog_at", "dismissed_reason", "snoozed_until", "intent_trend", "high_intent_payload", "high_intent",
        "last_resubmit_key", "review_round", "review_loop_error", "review_loop_state", "review_execution_id",
    ):  # fmt: skip
        op.drop_column("sourcing_accounts", column)
