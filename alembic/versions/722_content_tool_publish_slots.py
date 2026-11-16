"""Publish slots for tools other than the website (X-2): the slot switches and one row per piece that goes to a tool.

Revision ID: 722
Revises: 721
Create Date: 2026-11-17

Two new tables and three slot rows, every one OFF. Nothing existing changes. No What's new row: nothing people see changes until a slot's screen ships (its own release).
The number is a placeholder until Build renumbers it onto its train.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "722"
down_revision = "721"
branch_labels = None
depends_on = None

SLOTS = ("marketing.social_publish", "marketing.email_publish", "marketing.mail_draft")


def upgrade() -> None:
    op.create_table(
        "content_publish_slots",
        sa.Column("key", sa.String(48), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("settings", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "content_tool_publishes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("piece_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("content_pieces.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("slot", sa.String(48), nullable=False),
        sa.Column("state", sa.String(16), nullable=False, server_default="none"),
        sa.Column("key", sa.String(64)),
        sa.Column("external_id", sa.String(200)),
        sa.Column("url", sa.Text()),
        sa.Column("details", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("note", sa.Text()),
        sa.Column("checked_at", sa.DateTime()),
        sa.Column("acted_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("acted_at", sa.DateTime()),
        sa.Column("live_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_content_tool_publishes_state", "content_tool_publishes", ["state", "checked_at"])
    for key in SLOTS:
        op.get_bind().execute(sa.text("INSERT INTO content_publish_slots (key, enabled, settings) VALUES (:key, false, '{}'::jsonb) ON CONFLICT DO NOTHING"), {"key": key})


def downgrade() -> None:
    op.drop_index("ix_content_tool_publishes_state", table_name="content_tool_publishes")
    op.drop_table("content_tool_publishes")
    op.drop_table("content_publish_slots")
