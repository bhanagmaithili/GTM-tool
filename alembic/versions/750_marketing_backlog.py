"""Marketing backlog (X-8): candidate items per channel and their trail.

Revision ID: 750
Revises: 726
Create Date: 2026-11-17

Marketing only. The number is a placeholder until Build renumbers it onto its train. No Studio slot is seeded here (that is phase 4) and nothing is sent.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "750"
down_revision = "726"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "marketing_backlog_items",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("channel_id", sa.Uuid(), sa.ForeignKey("mp_channel.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False, server_default="content_topic"),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("why_now", sa.Text()),
        sa.Column("evidence", JSONB(), nullable=False, server_default="[]"),
        sa.Column("target_phrase", sa.String(300)),
        sa.Column("audience", sa.String(300)),
        sa.Column("angle", sa.String(300)),
        sa.Column("suggested_format", sa.String(60)),
        sa.Column("priority", sa.Integer()),
        sa.Column("fact_ids", JSONB(), nullable=False, server_default="[]"),
        sa.Column("source", sa.String(10), nullable=False, server_default="person"),
        sa.Column("added_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("status", sa.String(12), nullable=False, server_default="suggested"),
        sa.Column("reject_reason", sa.Text()),
        sa.Column("accepted_by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("accepted_at", sa.DateTime()),
        sa.Column("sequence_id", sa.Uuid()),
        sa.Column("run_id", sa.Uuid()),
        sa.Column("piece_id", sa.Uuid()),
        sa.Column("fingerprint", sa.String(120)),
        sa.Column("dedupe_key", sa.String(300), nullable=False),
        sa.Column("idempotency_key", sa.String(120)),
        sa.Column("studio_run_id", sa.Uuid()),
        sa.Column("awaiting_approval", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_marketing_backlog_channel_status", "marketing_backlog_items", ["channel_id", "status"])
    op.create_index("uq_marketing_backlog_fingerprint", "marketing_backlog_items", ["channel_id", "fingerprint"], unique=True, postgresql_where=sa.text("fingerprint IS NOT NULL"))
    op.create_index("uq_marketing_backlog_open_title", "marketing_backlog_items", ["channel_id", "dedupe_key"], unique=True, postgresql_where=sa.text("status IN ('suggested','accepted','scheduled')"))
    op.create_index("uq_marketing_backlog_idempotency", "marketing_backlog_items", ["channel_id", "idempotency_key"], unique=True, postgresql_where=sa.text("idempotency_key IS NOT NULL"))
    op.create_table(
        "marketing_backlog_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("item_id", sa.Uuid(), sa.ForeignKey("marketing_backlog_items.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("by_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("body", sa.Text()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_marketing_backlog_events_item", "marketing_backlog_events", ["item_id", "created_at"])


def downgrade() -> None:
    op.drop_table("marketing_backlog_events")
    op.drop_table("marketing_backlog_items")
