"""Send to platforms: the conversion events built from the stages a person reached, for a person to review and send to each ad platform.

Revision ID: 922
Revises: 921
Create Date: 2026-12-04

Additive and reversible: one new table. Nothing is sent by this migration, and a row is sent only when a person clicks Send.
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "922"
down_revision = "921"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "platform_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("lead_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("inbound_leads.id", ondelete="CASCADE"), nullable=False),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("stage", sa.String(16), nullable=False),
        sa.Column("event_time", sa.DateTime(), nullable=False),
        sa.Column("value", sa.Numeric(14, 2), nullable=False, server_default="0"),
        sa.Column("currency", sa.String(3), nullable=False, server_default="USD"),
        sa.Column("identifier_kind", sa.String(16)),
        sa.Column("identifier", sa.String(200)),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("reason", sa.Text()),
        sa.Column("batch_date", sa.Date(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("sent_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("sent_at", sa.DateTime()),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("lead_id", "platform", "stage", name="uq_platform_events_once"),
    )
    op.create_index("ix_platform_events_platform_status", "platform_events", ["platform", "status"])


def downgrade() -> None:
    op.drop_index("ix_platform_events_platform_status", table_name="platform_events")
    op.drop_table("platform_events")
