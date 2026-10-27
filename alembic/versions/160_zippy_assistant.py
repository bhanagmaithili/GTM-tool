"""Zippy, rebuilt: conversations, the changes Zippy proposes, and a log of every AI call.

- ``assistant_threads``: one conversation, owned by the person who started it,
  remembering the record it started on.
- ``assistant_messages``: each turn. ``api_messages`` holds the exact messages
  exchanged with Claude (thinking, tool calls and results included), replayed
  unchanged on the next turn; ``display`` is what the panel shows.
- ``assistant_actions``: every write Zippy proposes. Nothing changes until the
  person clicks Apply on the card; the outcome is kept as an audit trail.
- ``ai_calls``: one row per request to a model, with tokens and cost, so spend
  is visible per person and feature.
- ``ai_settings``: what admins set for Zippy: the monthly spend limit per
  person and the company context Zippy works from.

The classic ``zippy_conversations`` and ``zippy_messages`` tables stay as they
are for the classic app.

Revision ID: 160
Revises: 159
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "160"
down_revision = "159"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def _now() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "assistant_threads",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False, server_default="New conversation"),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("context", postgresql.JSONB()),
        _now(),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_assistant_threads_user_updated", "assistant_threads", ["user_id", sa.text("updated_at DESC")])
    op.create_table(
        "assistant_messages",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("thread_id", UUID, sa.ForeignKey("assistant_threads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("seq", sa.Integer(), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("api_messages", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("display", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("status", sa.String(16), nullable=False, server_default="ok"),
        sa.Column("model", sa.String(64)),
        sa.Column("cost_usd", sa.Numeric(10, 5)),
        _now(),
        sa.UniqueConstraint("thread_id", "seq", name="uq_assistant_messages_thread_seq"),
    )
    op.create_table(
        "assistant_actions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("thread_id", UUID, sa.ForeignKey("assistant_threads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", UUID, sa.ForeignKey("assistant_messages.id", ondelete="CASCADE")),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(40), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False, server_default="pending"),
        sa.Column("result", postgresql.JSONB()),
        _now(),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_assistant_actions_thread", "assistant_actions", ["thread_id"])
    op.create_table(
        "ai_calls",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("feature", sa.String(40), nullable=False),
        sa.Column("model", sa.String(64), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("output_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_read_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cache_write_tokens", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Numeric(10, 5), nullable=False, server_default="0"),
        sa.Column("latency_ms", sa.Integer()),
        sa.Column("outcome", sa.String(24), nullable=False),
        sa.Column("error", sa.Text()),
        _now(),
    )
    op.create_index("ix_ai_calls_user_created", "ai_calls", ["user_id", "created_at"])
    op.create_table(
        "ai_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("monthly_limit_usd", sa.Numeric(10, 2)),
        sa.Column("company_context", sa.Text()),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("id = 1", name="ck_ai_settings_single_row"),
    )


def downgrade() -> None:
    op.drop_table("ai_settings")
    op.drop_index("ix_ai_calls_user_created", table_name="ai_calls")
    op.drop_table("ai_calls")
    op.drop_index("ix_assistant_actions_thread", table_name="assistant_actions")
    op.drop_table("assistant_actions")
    op.drop_table("assistant_messages")
    op.drop_index("ix_assistant_threads_user_updated", table_name="assistant_threads")
    op.drop_table("assistant_threads")
