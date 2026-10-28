"""One inbox for alerts, and the alert rules the Head of Sales sets (owner decisions, 2026-10-27).

- ``notifications.snoozed_until``: an alert someone snoozed stays out of their inbox until then.
  Done is the existing ``dismissed_at``; read is ``read_at``.
- ``alert_rules``: one row per built-in alert (a first meeting nobody has marked qualified, a deal
  with no stage progress, thin pipeline coverage, an SDR behind pace...), with who gets it, when,
  and who it escalates to. Every rule starts switched off, so nobody gets a new alert until the
  Head of Sales turns it on in Settings.

Revision ID: 170
Revises: 169
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "170"
down_revision = "169"
branch_labels = None
depends_on = None

UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("notifications", sa.Column("snoozed_until", sa.DateTime(timezone=True)))
    op.create_index("ix_notifications_user_created", "notifications", ["user_id", "created_at"])
    op.create_table(
        "alert_rules",
        sa.Column("key", sa.String(48), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("settings", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("updated_by_id", UUID, sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("alert_rules")
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_column("notifications", "snoozed_until")
