"""Per-user preferences and workspace picklists.

- ``user_preferences``: what each person chose for themselves (table columns,
  saved views), kept server-side so it follows them across devices.
- ``picklists``: a workspace's own options for a field (labels, colours,
  order, behaviour flags). A field without a row uses the defaults in code, so
  nothing has to be configured before the CRM is useful.

Revision ID: 159
Revises: 158
Create Date: 2026-10-27
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "159"
down_revision = "158"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "user_preferences",
        sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("key", sa.String(100), primary_key=True),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_table(
        "picklists",
        sa.Column("entity", sa.String(50), primary_key=True),
        sa.Column("field", sa.String(50), primary_key=True),
        sa.Column("options", postgresql.JSONB(), nullable=False),
        sa.Column("updated_by_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("picklists")
    op.drop_table("user_preferences")
